"""Pure-stdlib shared craft shell, SVG defs, CSS/JS bridge, and param coercers for Kit v2."""

from __future__ import annotations

import html as html_lib
import json
import math
import re
from typing import Any


def _js_str(val: str) -> str:
    """Encode a Python string as a safe JS string literal inside <script>."""
    return (
        json.dumps(str(val)).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    )


def _safe_float(
    raw: Any,
    default: float,
    lo: float | None = None,
    hi: float | None = None,
) -> float:
    if isinstance(raw, bool):
        val = default
    else:
        try:
            val = float(raw)
        except (TypeError, ValueError):
            val = default
    if not math.isfinite(val):
        val = default
    if lo is not None:
        val = max(lo, val)
    if hi is not None:
        val = min(hi, val)
    return val


def _safe_int(
    raw: Any,
    default: int,
    lo: int | None = None,
    hi: int | None = None,
) -> int:
    if isinstance(raw, bool):
        val = default
    else:
        try:
            fval = float(raw)
            val = int(round(fval)) if math.isfinite(fval) else default
        except (TypeError, ValueError):
            val = default
    if lo is not None:
        val = max(lo, val)
    if hi is not None:
        val = min(hi, val)
    return val


_STANDALONE_BAD_STR_RE = re.compile(r"\b(?:nan|inf|infinity)\b", re.IGNORECASE)


def _safe_str(raw: Any, default: str, *, max_len: int = 64) -> str:
    if raw is None or isinstance(raw, (bool, int, float)):
        return default
    s = str(raw).strip()
    if not s or "$" in s or _STANDALONE_BAD_STR_RE.search(s):
        return default
    return s[:max_len]


def _parse_flag(raw: Any, default: bool = False) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    s = str(raw).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return default


_THEME_VARS_LIGHT = (
    "--bg:#f7f5f0;--surface:#ffffff;--text:#1e1b18;--text-2:#575049;--text-dim:#6e665d;"
    "--border:#e3ddd1;--border-bright:#8a8175;--accent:#a84b18;--accent-dim:#f3e7dc;--on-accent:#ffffff;"
    "--info:#2c6a9e;--ok:#2a7b4f;--warn:#9a5700;--risk:#b83c32;--pct:50%;"
    "--grid-dot:rgba(110,102,93,0.16);"
    '--lk-font-body:system-ui,-apple-system,"Segoe UI",sans-serif;'
    '--lk-font-serif:"Lora",Georgia,"Noto Serif CJK SC","Source Han Serif SC",serif;'
    '--lk-font-mono:ui-monospace,"Cascadia Code","JetBrains Mono",SFMono-Regular,Menlo,Consolas,monospace;'
)
_THEME_VARS_DARK = (
    "--bg:#161412;--surface:#201d1a;--text:#efeae2;--text-2:#b5ada3;--text-dim:#9e968c;"
    "--border:#36312c;--border-bright:#6e665c;--accent:#e0834f;--accent-dim:#3a261c;--on-accent:#1a1410;"
    "--info:#6cb0e8;--ok:#5cc288;--warn:#e6b252;--risk:#e87066;--pct:50%;"
    "--grid-dot:rgba(163,155,144,0.14);"
    '--lk-font-body:system-ui,-apple-system,"Segoe UI",sans-serif;'
    '--lk-font-serif:"Lora",Georgia,"Noto Serif CJK SC","Source Han Serif SC",serif;'
    '--lk-font-mono:ui-monospace,"Cascadia Code","JetBrains Mono",SFMono-Regular,Menlo,Consolas,monospace;'
)

_SHARED_CSS = (
    f":root{{{_THEME_VARS_LIGHT}}}"
    f':root[data-theme="dark"]{{{_THEME_VARS_DARK}}}'
    f'@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{{_THEME_VARS_DARK}}}}}'
    "html,body{margin:0;overflow-x:hidden;overflow-y:auto;}"
    "body{padding:12px;background:var(--bg);color:var(--text);"
    "font:400 14px/1.55 var(--lk-font-body);}"
    ".kit-card{max-width:52rem;margin:0 auto;display:grid;gap:8px;}"
    ".kit-head h1{margin:0 0 2px;font-size:15px;font-weight:600;}"
    ".kit-sub{margin:0;font-size:12.5px;color:var(--text-2);}"
    ".ctrl-bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;"
    "padding:8px 10px;border:1px solid var(--border);"
    "border-radius:8px;background:var(--surface);}"
    ".ctrl-bar label{display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--text);}"
    ".ctrl-bar button{padding:5px 10px;border-radius:6px;"
    "border:1px solid var(--border-bright);"
    "background:var(--surface);color:var(--text);cursor:pointer;font-size:12.5px;}"
    ".lk-slider{-webkit-appearance:none;appearance:none;width:132px;height:4px;border-radius:999px;"
    "background:linear-gradient(90deg,var(--accent) var(--pct,50%),var(--border) var(--pct,50%));"
    "outline:none;cursor:pointer;vertical-align:middle;}"
    ".lk-slider::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;width:18px;height:18px;"
    "border-radius:50%;background:var(--surface);border:2px solid var(--accent);"
    "box-shadow:0 1px 4px rgba(30,27,24,0.18);cursor:pointer;"
    "transition:transform 120ms cubic-bezier(0.22,1,0.36,1);}"
    ".lk-slider:active::-webkit-slider-thumb{transform:scale(0.95);}"
    ".lk-slider::-moz-range-thumb{width:18px;height:18px;border-radius:50%;"
    "background:var(--surface);border:2px solid var(--accent);"
    "box-shadow:0 1px 4px rgba(30,27,24,0.18);cursor:pointer;}"
    ".lk-seg{display:inline-flex;flex-wrap:wrap;gap:3px;padding:3px;border-radius:999px;"
    "border:1px solid var(--border);background:var(--bg);}"
    ".lk-seg button{padding:4px 10px;border:0;border-radius:999px;background:transparent;"
    "color:var(--text-2);font-size:12.5px;font-weight:500;cursor:pointer;"
    "transition:background-color 160ms cubic-bezier(0.22,1,0.36,1),color 160ms cubic-bezier(0.22,1,0.36,1);}"
    '.lk-seg button[aria-pressed="true"]{background:var(--surface);color:var(--accent);'
    "font-weight:600;box-shadow:0 1px 2px rgba(30,27,24,0.10);}"
    ".lk-kpi-bar{display:flex;flex-wrap:wrap;gap:8px;font-size:12.5px;"
    "font-variant-numeric:tabular-nums;color:var(--text);}"
    ".lk-kpi{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:6px;"
    "border:1px solid var(--border);background:var(--surface);color:var(--text);"
    "font-variant-numeric:tabular-nums;}"
    ".lk-kpi b{font-weight:600;color:var(--accent);}"
    ".readout{display:flex;flex-wrap:wrap;gap:8px;font-size:12.5px;"
    "font-variant-numeric:tabular-nums;color:var(--text);}"
    ".pill{padding:3px 8px;border-radius:6px;background:var(--accent-dim);"
    "color:var(--text);}"
    ".tab-btn.is-on{background:var(--accent);color:var(--on-accent);border-color:var(--accent);}"
    ".ve-steps{margin:0;display:grid;gap:6px;}"
    ".ve-steps figcaption{font-size:12.5px;color:var(--text-2);}"
    ".ve-notes{border:1px solid var(--border);border-radius:6px;padding:6px 10px;"
    "background:var(--surface);font-size:12.5px;color:var(--text-2);}"
    ".ve-notes summary{cursor:pointer;font-weight:600;color:var(--text);}"
    ".ve-notes .ve-cap{margin:6px 0 2px;padding-left:18px;display:grid;gap:2px;}"
    ".c-blue rect,.c-teal rect,.c-amber rect,.c-green rect{fill:var(--surface);stroke:var(--info);}"
    ".ve-e{fill:none;stroke:var(--accent);stroke-width:2.2;}"
    ".ve-svg{width:100%;height:auto;display:block;}"
    ".lk-zoom{display:none;}"
    "@media(max-width:520px){"
    ".kit-card,.ve-steps{grid-template-columns:minmax(0,1fr);}"
    ".ve-steps>.frame{min-width:0;overflow-x:auto;overscroll-behavior-x:contain;}"
    ".lk-zoom{display:inline-flex;align-items:center;justify-self:end;min-height:44px;"
    "padding:0 12px;background:var(--surface);border:1px solid var(--border-bright);"
    "border-radius:8px;color:var(--accent);font:inherit;cursor:pointer;}"
    ".lk-zoom:focus-visible,.frame:focus-visible{outline:2px solid var(--accent);outline-offset:2px;}"
    ".frame.lk-expanded>.ve-svg{min-width:680px;}"
    ".frame.lk-expanded>.ve-svg[data-zoom-view]{min-width:0;max-width:368px;"
    "max-height:none;margin-inline:auto;}}"
    ".t{font-size:14px;font-weight:600;fill:var(--text);}"
    ".th{font-size:13px;font-weight:600;fill:var(--accent);text-anchor:middle;}"
    ".ts{font-size:12px;fill:var(--text-2);}"
    ".ve-el{font-size:13px;font-weight:600;fill:var(--accent);}"
    ".lk-halo{paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round;}"
    ".lk-var{font-family:var(--lk-font-serif);font-style:italic;font-variant-numeric:lining-nums tabular-nums;}"
    "svg text,svg tspan{font-variant-numeric:lining-nums tabular-nums;}"
    "@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;}}"
)

_BRIDGE_SOURCE = (
    "(function(){var r=document.documentElement;"
    "var NS=(document.querySelector('svg')||{}).namespaceURI||'',CJK=/[\\u4e00-\\u9fff]/;"
    "var SUBM={'\\u2080':'0','\\u2081':'1','\\u2082':'2','\\u2083':'3','\\u2084':'4','\\u2085':'5','\\u2086':'6','\\u2087':'7','\\u2088':'8','\\u2089':'9','\\u2099':'n','\\u2090':'a','\\u1d62':'i','\\u2c7c':'j','\\u2096':'k','\\u2098':'m','\\u209a':'p','\\u1d63':'r','\\u209c':'t','\\u2093':'x','\\u208b':'-','\\u208a':'+'};"
    "var SUPM={'\\u2070':'0','\\u00b9':'1','\\u00b2':'2','\\u00b3':'3','\\u2074':'4','\\u2075':'5','\\u2076':'6','\\u2077':'7','\\u2078':'8','\\u2079':'9','\\u207f':'n','\\u02e3':'x','\\u1d57':'t','\\u1d56':'p','\\u207b':'-','\\u207a':'+'};"
    "var SUBC=/[\\u2080-\\u2089\\u2099\\u2090\\u1d62\\u2c7c\\u2096\\u2098\\u209a\\u1d63\\u209c\\u2093\\u208b\\u208a]/g;"
    "var SUPC=/[\\u2070\\u00b9\\u00b2\\u00b3\\u2074-\\u2079\\u207f\\u02e3\\u1d57\\u1d56\\u207b\\u207a]/g;"
    "var U=String.fromCharCode(95),K=String.fromCharCode(94),KE='\\\\'+K,NEED_S=new RegExp('['+U+KE+']');"
    "var CHEM_EL={H:1,He:1,Li:1,Be:1,B:1,C:1,N:1,O:1,F:1,Ne:1,Na:1,Mg:1,Al:1,Si:1,P:1,S:1,Cl:1,Ar:1,K:1,Ca:1,Sc:1,Ti:1,V:1,Cr:1,Mn:1,Fe:1,Co:1,Ni:1,Cu:1,Zn:1,Ga:1,Ge:1,As:1,Se:1,Br:1,Kr:1,Rb:1,Sr:1,Y:1,Zr:1,Nb:1,Mo:1,Tc:1,Ru:1,Rh:1,Pd:1,Ag:1,Cd:1,In:1,Sn:1,Sb:1,Te:1,I:1,Xe:1,Cs:1,Ba:1,La:1,Ce:1,Pr:1,Nd:1,Pm:1,Sm:1,Eu:1,Gd:1,Tb:1,Dy:1,Ho:1,Er:1,Tm:1,Yb:1,Lu:1,Hf:1,Ta:1,W:1,Re:1,Os:1,Ir:1,Pt:1,Au:1,Hg:1,Tl:1,Pb:1,Bi:1,Po:1,At:1,Rn:1,Fr:1,Ra:1,Ac:1,Th:1,Pa:1,U:1};"
    "var TOK=new RegExp('('+KE+'\\\\{[\\\\s\\\\S]+?\\\\}|'+KE+'[A-Za-z0-9\\\\u0370-\\\\u03ff+\\\\-]+|'+U+'\\\\{[\\\\s\\\\S]+?\\\\}|'+U+'[A-Za-z0-9\\\\u0370-\\\\u03ff\\\\u4e00-\\\\u9fff]+|[\\\\u2080-\\\\u2089\\\\u2099\\\\u2090\\\\u1d62\\\\u2c7c\\\\u2096\\\\u2098\\\\u209a\\\\u1d63\\\\u209c\\\\u2093\\\\u208b\\\\u208a]+|[\\\\u2070\\\\u00b9\\\\u00b2\\\\u00b3\\\\u2074-\\\\u2079\\\\u207f\\\\u02e3\\\\u1d57\\\\u1d56\\\\u207b\\\\u207a]+|\\\\d*(?:[A-Z][a-z]?\\\\d*|\\\\([A-Za-z0-9]+\\\\)\\\\d+)+|[A-Za-z]\\\\d{1,2})','g');"
    "var _normBusy=false,_mo=null;"
    "function mkT(txt,at,ns){var u=ns||NS||(document.querySelector('svg')||{}).namespaceURI||'';var e=u?document.createElementNS(u,'tspan'):document.createElement('tspan');for(var k in at)e.setAttribute(k,at[k]);e.textContent=txt;return e;}"
    "function splitChemTok(tok){var m0=tok.match(/^(\\d*)/);var coef=m0?m0[1]:'',body=tok.slice(coef.length);"
    "if(!body||!/\\d/.test(body))return null;"
    "if(tok.length<=3&&/^[A-Za-z]\\d/.test(tok)&&!/\\D/.test(tok.slice(1)))return [{k:'n',v:tok.charAt(0)},{k:'sub',v:tok.slice(1)}];"
    "var segs=[],re=/([A-Z][a-z]?)(\\d*)|([()])(\\d*)/g,pos=0,m;"
    "while((m=re.exec(body))!==null){if(m.index!==pos)return null;pos=re.lastIndex;"
    "if(m[1]){if(!CHEM_EL[m[1]])return null;segs.push({k:'n',v:m[1]});if(m[2])segs.push({k:'sub',v:m[2]});}"
    "else{segs.push({k:'n',v:m[3]});if(m[4])segs.push({k:'sub',v:m[4]});}}"
    "if(pos!==body.length)return null;if(coef)segs.unshift({k:'n',v:coef});return segs;}"
    "function splitParts(full){var parts=[],last=0;TOK.lastIndex=0;var m;"
    "while((m=TOK.exec(full))!==null){var all=m[0],idx=m.index,end=idx+all.length;"
    "if(all.charAt(0)===K){if(idx>last)parts.push({k:'n',v:full.slice(last,idx)});parts.push({k:'sup',v:all.charAt(1)==='{'?all.slice(2,-1):all.slice(1)});last=end;}"
    "else if(all.charAt(0)===U){if(idx>last)parts.push({k:'n',v:full.slice(last,idx)});parts.push({k:'sub',v:all.charAt(1)==='{'?all.slice(2,-1):all.slice(1)});last=end;}"
    "else if(SUBC.test(all)){SUBC.lastIndex=0;if(idx>last)parts.push({k:'n',v:full.slice(last,idx)});parts.push({k:'sub',v:all.replace(SUBC,function(c){return SUBM[c]||c;})});last=end;}"
    "else if(SUPC.test(all)){SUPC.lastIndex=0;if(idx>last)parts.push({k:'n',v:full.slice(last,idx)});parts.push({k:'sup',v:all.replace(SUPC,function(c){return SUPM[c]||c;})});last=end;}"
    "else{SUBC.lastIndex=0;SUPC.lastIndex=0;"
    "var bOk=(idx===0)||!/[A-Za-z0-9]/.test(full.charAt(idx-1));"
    "var aOk=(end===full.length)||!/[A-Za-z0-9]/.test(full.charAt(end));"
    "var isId=(all.length<=3&&/^[A-Za-z]\\d/.test(all)&&!/\\D/.test(all.slice(1)))&&end<full.length&&full.charAt(end)==='-'&&/\\d/.test(full.charAt(end+1)||'');"
    "var cParts=(bOk&&aOk&&!isId)?splitChemTok(all):null;"
    "if(cParts){if(idx>last)parts.push({k:'n',v:full.slice(last,idx)});for(var ci=0;ci<cParts.length;ci++)parts.push(cParts[ci]);last=end;}}}"
    "SUBC.lastIndex=0;SUPC.lastIndex=0;"
    "if(last<full.length)parts.push({k:'n',v:full.slice(last)});"
    "var merged=[];for(var mi=0;mi<parts.length;mi++){var mp=parts[mi];if(!mp.v)continue;"
    "if(mp.k==='n'&&merged.length&&merged[merged.length-1].k==='n'){merged[merged.length-1].v+=mp.v;}else{merged.push({k:mp.k,v:mp.v});}}return merged;}"
    "function hasSplitParts(parts){for(var i=0;i<parts.length;i++){if(parts[i].k!=='n')return true;}return false;}"
    "function buildTspans(parts,needCjk,initDy,extraAt){var out=[],pdy=0,first=true;"
    "for(var i=0;i<parts.length;i++){var p=parts[i];if(!p.v)continue;"
    "var dOff=first?(initDy||0):0;first=false;"
    "if(p.k==='sub'){var dyv=0.28-pdy+dOff;var at={dy:dyv.toFixed(2)+'em','font-size':'0.72em'};if(extraAt){for(var ek in extraAt)if(!at[ek])at[ek]=extraAt[ek];}"
    "var sp=mkT(p.v,at);if(CJK.test(p.v))sp.style.fontStyle='normal';out.push(sp);pdy=0.20;}"
    "else if(p.k==='sup'){var dyv=-0.40-pdy+dOff;var at={dy:dyv.toFixed(2)+'em','font-size':'0.72em'};if(extraAt){for(var ek in extraAt)if(!at[ek])at[ek]=extraAt[ek];}"
    "var sp=mkT(p.v,at);if(CJK.test(p.v))sp.style.fontStyle='normal';out.push(sp);pdy=-0.29;}"
    "else{var at={};if(extraAt){for(var ek in extraAt)at[ek]=extraAt[ek];}"
    "var ndy=-pdy+dOff;if(Math.abs(ndy)>1e-4)at.dy=ndy.toFixed(2)+'em';pdy=0;"
    "if(needCjk){var segs=p.v.split(/([\\u4e00-\\u9fff]+)/);for(var q=0;q<segs.length;q++){var sg=segs[q];if(!sg)continue;"
    "var sat={};if(at.dy){sat.dy=at.dy;delete at.dy;}var sp=mkT(sg,sat);"
    "if(CJK.test(sg))sp.style.fontStyle='normal';else if(/[A-Za-z]/.test(sg))sp.setAttribute('class','lk-var');"
    "out.push(sp);}}else{out.push(mkT(p.v,at));}}}"
    "if(Math.abs(pdy)>1e-4&&out.length){var rst=mkT('\\u200b',{dy:(-pdy).toFixed(2)+'em'});out.push(rst);}return out;}"
    "function normTextEl(t){if(!t||t.tagName.toLowerCase()!=='text')return;"
    "var cs=typeof getComputedStyle==='function'?getComputedStyle(t):null;"
    "var hasLk=t.classList&&t.classList.contains('lk-var');"
    "var isIt=hasLk||(cs&&(cs.fontStyle==='italic'||cs.fontStyle==='oblique'));"
    "var full=t.textContent||'';"
    "var ts=t.querySelectorAll?t.querySelectorAll('tspan'):[];"
    "var needCjk=isIt&&CJK.test(full);"
    "if(ts.length===0){"
    "var parts=splitParts(full);var hs=hasSplitParts(parts);"
    "if(!hs&&!needCjk)return;"
    "if(needCjk){if(hasLk)t.classList.remove('lk-var');t.style.fontStyle='normal';}"
    "while(t.firstChild)t.removeChild(t.firstChild);"
    "var nodes=buildTspans(parts,needCjk,0,null);for(var i=0;i<nodes.length;i++)t.appendChild(nodes[i]);return;}"
    "if(needCjk){if(hasLk)t.classList.remove('lk-var');t.style.fontStyle='normal';}"
    "var kids=[];for(var k=0;k<t.childNodes.length;k++)kids.push(t.childNodes[k]);"
    "for(var k=0;k<kids.length;k++){var ch=kids[k];"
    "if(ch.nodeType===3){var txt=ch.nodeValue||'';var ps=splitParts(txt);"
    "if(hasSplitParts(ps)||(needCjk&&CJK.test(txt))){"
    "var rep=buildTspans(ps,needCjk,0,null);for(var r0=0;r0<rep.length;r0++)t.insertBefore(rep[r0],ch);t.removeChild(ch);}}"
    "else if(ch.nodeType===1&&ch.tagName.toLowerCase()==='tspan'){"
    "var bs=ch.getAttribute('baseline-shift')||'',fs=ch.getAttribute('font-size')||'';"
    "var isStyled=bs==='sub'||bs==='super'||(fs&&parseFloat(fs)<0.85)||(fs&&fs.indexOf('%')>0&&parseFloat(fs)<85);"
    "if(isStyled){var spCs=cs?getComputedStyle(ch):null;"
    "if(CJK.test(ch.textContent||'')&&((ch.classList&&ch.classList.contains('lk-var'))||(spCs&&(spCs.fontStyle==='italic'||spCs.fontStyle==='oblique')))){"
    "ch.classList&&ch.classList.remove('lk-var');ch.style.fontStyle='normal';}}else{"
    "var txt=ch.textContent||'';var ps=splitParts(txt);var spCs=cs?getComputedStyle(ch):null;"
    "var spIt=(ch.classList&&ch.classList.contains('lk-var'))||(spCs&&(spCs.fontStyle==='italic'||spCs.fontStyle==='oblique'));"
    "var spCjk=spIt&&CJK.test(txt);"
    "if(hasSplitParts(ps)||spCjk){var dyStr=ch.getAttribute('dy')||'';var initDy=dyStr?parseFloat(dyStr)||0:0;"
    "var ex={};var cls=ch.getAttribute('class'),fl=ch.getAttribute('fill');if(cls)ex['class']=cls;if(fl)ex.fill=fl;"
    "var rep=buildTspans(ps,spCjk,initDy,ex);for(var r0=0;r0<rep.length;r0++)t.insertBefore(rep[r0],ch);t.removeChild(ch);}}}}}"
    "function normAllSvgs(){if(_normBusy||typeof document.createElementNS!=='function')return;_normBusy=true;"
    "try{var ts=document.querySelectorAll('svg text');for(var i=0;i<ts.length;i++)normTextEl(ts[i]);}finally{if(_mo&&typeof _mo.takeRecords==='function')_mo.takeRecords();_normBusy=false;}}"
    "window.__lkNormSvg=normAllSvgs;"
    "window.__lkLerp=function(cur,target,alpha){"
    "var rm=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;"
    "if(rm)return target;"
    "var a=(typeof alpha==='number'&&alpha>0&&alpha<=1)?alpha:0.22;"
    "var d=target-cur;"
    "return Math.abs(d)<0.001?target:cur+d*a;};"
    "function syncSliders(){var sls=document.querySelectorAll('input.lk-slider');"
    "for(var i=0;i<sls.length;i++){var el=sls[i];"
    "var mn=parseFloat(el.min||'0'),mx=parseFloat(el.max||'100'),v=parseFloat(el.value||'0');"
    "var pct=mx>mn?((v-mn)/(mx-mn)*100):50;"
    "if(pct<0)pct=0;if(pct>100)pct=100;"
    "el.style.setProperty('--pct',pct.toFixed(1)+'%');}}"
    "function postH(){var id=r.getAttribute('data-kit-id')||(document.body&&document.body.getAttribute('data-kit-id'))||'';"
    "var nm=document.querySelector('meta[name=\"lucern-kit-nonce\"]');"
    "var nc=nm?nm.getAttribute('content')||'':'';"
    "var c=document.querySelector('.kit-card');"
    "var h=c?Math.ceil(c.getBoundingClientRect().height+24):document.documentElement.scrollHeight;"
    "if(window.parent&&window.parent!==window){"
    "window.parent.postMessage({type:'lucern-kit-height',id:id,height:h,nonce:nc},'*');}}"
    "window.addEventListener('load',function(){syncSliders();normAllSvgs();postH();});"
    "window.addEventListener('message',function(e){"
    "if(!e||e.source!==window.parent)return;"
    "var eo=e.origin||'',lo=(typeof location!=='undefined'&&location.origin)?location.origin:'';"
    "var rf='';try{rf=document.referrer?new URL(document.referrer).origin:'';}catch(_){}"
    "if(eo&&eo!=='null'&&eo!==lo&&(!rf||eo!==rf))return;"
    "var d=e.data;if(!d||typeof d!=='object'||typeof d.type!=='string')return;"
    "var nm=document.querySelector('meta[name=\"lucern-kit-nonce\"]');"
    "var nc=nm?nm.getAttribute('content')||'':'';"
    "var isLk=d.type.indexOf('lk:')===0;"
    "if(isLk||d.v===2){if(d.v!==2||!nc||d.nonce!==nc)return;}"
    "else{if(nc&&d.type!=='lucern-theme'&&d.nonce!==nc)return;}"
    "try{var js=JSON.stringify(d);"
    "var bl=typeof TextEncoder!=='undefined'?new TextEncoder().encode(js).length:encodeURIComponent(js).replace(/%[A-Fa-f0-9]{2}/g,'x').length;"
    "if(bl>65536)return;}catch(_){return;}"
    "if((d.type==='lucern-theme'||d.type==='lk:theme')&&(d.theme==='light'||d.theme==='dark')){"
    "r.dataset.theme=d.theme;return;}"
    "if(d.type==='lk:set-params'||d.type==='lucern-kit-params'){"
    "var vals=d.values||d.params;if(!vals||typeof vals!=='object')return;"
    "if(typeof window.__lkSetParams==='function')window.__lkSetParams(vals);"
    "var slMap={x:'nl-x',prior:'pb-prior',tpr:'pb-tpr',fpr:'pb-fpr',rho_obj:'hb-rho',depth_cm:'hb-h',r_rh:'jc-r',drop_vol_ml:'ab-v',n:'ph-n',alpha:'ph-alpha',delta:'ph-delta',light:'pr-light',k:'fn-k'};"
    "var scaleMap={prior:10,tpr:10,fpr:10,rho_obj:10,alpha:100,delta:10,k:10};"
    "var segMap={mode:'nl-mode',preset:'pb-preset',fault:'jc-flt',pair:'ab-pair',tab:'ph-tab',conf:'ph-conf',perturb:'pr-perturb',fn_type:'fn-tab'};"
    "var ks=Object.keys(vals);"
    "for(var i=0;i<ks.length;i++){var k=ks[i];"
    "var sg=(segMap[k]?document.getElementById(segMap[k]):null)||(!/[\"\\\\]/.test(k)?document.querySelector('[data-param=\"'+k+'\"]'):null);"
    "if(sg&&sg.querySelectorAll){var bs=sg.querySelectorAll('button');var svStr=String(vals[k]);"
    "for(var j=0;j<bs.length;j++){var bv=bs[j].getAttribute('data-val')||bs[j].value;"
    "if(bv===svStr){bs[j].click();break;}}}}"
    "for(var i=0;i<ks.length;i++){var k=ks[i];"
    "var el=(slMap[k]?document.getElementById(slMap[k]):null)||(!/[\"\\\\]/.test(k)?document.querySelector('input[data-param=\"'+k+'\"]'):null);"
    "if(el&&el.tagName==='INPUT'){var sv=Number(vals[k])*(scaleMap[k]||1);"
    "if(isFinite(sv)){var mn=el.min!==''?parseFloat(el.min):null;var mx=el.max!==''?parseFloat(el.max):null;"
    "if(mn!==null&&isFinite(mn)&&sv<mn)sv=mn;if(mx!==null&&isFinite(mx)&&sv>mx)sv=mx;"
    "el.value=String(sv);"
    "el.dispatchEvent(new Event('input',{bubbles:true}));"
    "el.dispatchEvent(new Event('change',{bubbles:true}));}}}"
    "syncSliders();postH();}});"
    "document.querySelectorAll('.ve-steps>.frame').forEach(function(frame,i){"
    "var svg=frame.querySelector('svg.ve-svg');if(!svg)return;"
    "var b=document.createElement('button');"
    "b.type='button';b.className='lk-zoom';frame.id=frame.id||'lk-frame-'+i;"
    "b.setAttribute('aria-controls',frame.id);"
    # A two-panel figure can reflow its groups without cloning or resetting the controls.
    "var normal=svg.getAttribute('viewBox'),stack=svg.getAttribute('data-zoom-view');"
    "function fit(open){frame.classList.toggle('lk-expanded',open);"
    "if(stack&&normal){var view=open?stack:normal;svg.setAttribute('viewBox',view);"
    "var size=view.split(' ');svg.querySelectorAll('[data-zoom-canvas]').forEach(function(bg){"
    "bg.setAttribute('width',size[2]);bg.setAttribute('height',size[3]);});"
    "svg.querySelectorAll('[data-zoom-shift]').forEach(function(g){"
    "if(open)g.setAttribute('transform',g.getAttribute('data-zoom-shift'));"
    "else g.removeAttribute('transform');});}"
    "b.setAttribute('aria-pressed',String(open));"
    "b.textContent=open?'__zoom_fit__':'__zoom_enlarge__';"
    "if(open){frame.tabIndex=0;frame.setAttribute('role','region');"
    "frame.setAttribute('aria-label',stack?svg.getAttribute('aria-label'):'__zoom_label__');}"
    "else{frame.removeAttribute('tabindex');frame.removeAttribute('role');"
    "frame.removeAttribute('aria-label');frame.scrollLeft=0;}}"
    "b.addEventListener('click',function(){fit(b.getAttribute('aria-pressed')!=='true');postH();});"
    "frame.parentNode.insertBefore(b,frame);fit(false);"
    "if(window.matchMedia){var mq=window.matchMedia('(max-width:520px)');"
    "if(mq.addEventListener)mq.addEventListener('change',function(){fit(false);});}});"
    "if(typeof ResizeObserver!=='undefined'){"
    "new ResizeObserver(postH).observe(document.querySelector('.kit-card')||r);}"
    "document.addEventListener('toggle',postH,true);"
    "document.addEventListener('input',function(e){if(e&&e.target&&e.target.classList&&e.target.classList.contains('lk-slider'))syncSliders();postH();},true);"
    "document.addEventListener('change',function(e){if(e&&e.target&&e.target.classList&&e.target.classList.contains('lk-slider'))syncSliders();postH();},true);"
    "document.addEventListener('click',function(e){var t=e&&e.target;"
    "if(t&&t.tagName==='BUTTON'&&t.getAttribute('data-go')==='reset'){setTimeout(function(){syncSliders();normAllSvgs();},0);}},true);"
    "if(typeof MutationObserver!=='undefined'){"
    "_mo=new MutationObserver(function(){normAllSvgs();});"
    "var _svgs=document.querySelectorAll('svg');for(var i=0;i<_svgs.length;i++){_mo.observe(_svgs[i],{childList:true,subtree:true,characterData:true});}}"
    "syncSliders();normAllSvgs();setTimeout(postH,0);})();"
)


def _zoom_labels(fit: str, enlarge: str, label: str) -> str:
    return (
        _BRIDGE_SOURCE.replace("__zoom_fit__", fit)
        .replace("__zoom_enlarge__", enlarge)
        .replace("__zoom_label__", label)
    )


_BRIDGE_JS = _zoom_labels("适应宽度", "放大图示", "放大图示，可左右滚动")
_BRIDGE_JS_EN = _zoom_labels(
    "Fit to width", "Enlarge diagram", "Enlarged diagram. Scroll horizontally."
)

_JS_SEG_HELPER = (
    "function _gs(id,df){var el=document.getElementById(id);if(!el)return df;"
    "var b=el.querySelector('button[aria-pressed=\"true\"]');"
    "return b?(b.getAttribute('data-val')||b.value||df):df;}"
    "function _ss(id,v){var el=document.getElementById(id);if(!el)return;"
    "var bs=el.querySelectorAll('button');for(var i=0;i<bs.length;i++){"
    "var bv=bs[i].getAttribute('data-val')||bs[i].value;"
    "bs[i].setAttribute('aria-pressed',bv===v?'true':'false');}}"
    "function _bs(id,fn){var el=document.getElementById(id);if(!el)return;"
    "el.addEventListener('click',function(e){var t=e.target;"
    "while(t&&t!==el&&t.tagName!=='BUTTON')t=t.parentNode;"
    "if(!t||t.tagName!=='BUTTON')return;"
    "var v=t.getAttribute('data-val')||t.value;_ss(id,v);fn();});}"
)

_VE_CAP_RE = re.compile(r'<ol\s+class="ve-cap">[\s\S]*?</ol>')
_HEAD_TITLE_RE = re.compile(r"<title>[^<]*</title>")
_HEADER_H1_RE = re.compile(r'(<header\s+class="kit-head">\s*<h1>)[^<]*(</h1>)')
_HEADER_SUB_RE = re.compile(r'(<p\s+class="kit-sub">)[^<]*(</p>)')
_SVG_TITLE_RE = re.compile(r"(<svg\b[^>]*>\s*<title>)[^<]*(</title>)")


def _defs_4layer(uid: str) -> str:
    """Shared 4-layer SVG <defs> block with unique template-prefixed IDs."""
    return (
        "<defs>"
        f'<pattern id="{uid}-dots" width="20" height="20" patternUnits="userSpaceOnUse">'
        '<circle cx="10" cy="10" r="0.9" fill="var(--grid-dot)"/>'
        "</pattern>"
        f'<linearGradient id="{uid}-g-acc" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="var(--accent)" stop-opacity="0.22"/>'
        '<stop offset="100%" stop-color="var(--accent)" stop-opacity="0.04"/>'
        "</linearGradient>"
        f'<linearGradient id="{uid}-g-info" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="var(--info)" stop-opacity="0.22"/>'
        '<stop offset="100%" stop-color="var(--info)" stop-opacity="0.04"/>'
        "</linearGradient>"
        f'<linearGradient id="{uid}-g-ok" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="var(--ok)" stop-opacity="0.20"/>'
        '<stop offset="100%" stop-color="var(--ok)" stop-opacity="0.04"/>'
        "</linearGradient>"
        f'<linearGradient id="{uid}-g-risk" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="var(--risk)" stop-opacity="0.20"/>'
        '<stop offset="100%" stop-color="var(--risk)" stop-opacity="0.04"/>'
        "</linearGradient>"
        f'<radialGradient id="{uid}-halo" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="var(--accent)" stop-opacity="0.28"/>'
        '<stop offset="100%" stop-color="var(--accent)" stop-opacity="0"/>'
        "</radialGradient>"
        f'<filter id="{uid}-glow" x="-30%" y="-30%" width="160%" height="160%">'
        '<feGaussianBlur stdDeviation="2.2" result="blur"/>'
        '<feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>'
        "</filter>"
        f'<marker id="{uid}-ah-acc" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M1,1.5 L8.5,5 L1,8.5 Z" fill="var(--accent)"/></marker>'
        f'<marker id="{uid}-ah-info" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M1,1.5 L8.5,5 L1,8.5 Z" fill="var(--info)"/></marker>'
        f'<marker id="{uid}-ah-ok" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M1,1.5 L8.5,5 L1,8.5 Z" fill="var(--ok)"/></marker>'
        f'<marker id="{uid}-ah-risk" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M1,1.5 L8.5,5 L1,8.5 Z" fill="var(--risk)"/></marker>'
        f'<marker id="{uid}-ah-txt" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M1,1.5 L8.5,5 L1,8.5 Z" fill="var(--text-2)"/></marker>'
        "</defs>"
    )


def _defs_4layer_extra(p: str, w: int, h: int, extra: str = "") -> str:
    return (
        f"<defs>"
        f'<pattern id="{p}-grid" width="20" height="20" patternUnits="userSpaceOnUse">'
        f'<circle cx="10" cy="10" r="0.9" fill="var(--grid-dot)"/>'
        f"</pattern>"
        f'<linearGradient id="{p}-wash-i" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="var(--info)" stop-opacity="0.22"/>'
        f'<stop offset="100%" stop-color="var(--info)" stop-opacity="0.04"/>'
        f"</linearGradient>"
        f'<linearGradient id="{p}-wash-a" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="var(--accent)" stop-opacity="0.22"/>'
        f'<stop offset="100%" stop-color="var(--accent)" stop-opacity="0.04"/>'
        f"</linearGradient>"
        f'<linearGradient id="{p}-wash-o" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="var(--ok)" stop-opacity="0.20"/>'
        f'<stop offset="100%" stop-color="var(--ok)" stop-opacity="0.04"/>'
        f"</linearGradient>"
        f'<linearGradient id="{p}-wash-r" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="var(--risk)" stop-opacity="0.20"/>'
        f'<stop offset="100%" stop-color="var(--risk)" stop-opacity="0.04"/>'
        f"</linearGradient>"
        f'<radialGradient id="{p}-halo" cx="50%" cy="50%" r="50%">'
        f'<stop offset="0%" stop-color="var(--accent)" stop-opacity="0.30"/>'
        f'<stop offset="100%" stop-color="var(--accent)" stop-opacity="0"/>'
        f"</radialGradient>"
        f'<marker id="{p}-ah-a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        f'<path d="M1 1.5L7 4L1 6.5Z" fill="var(--accent)"/></marker>'
        f'<marker id="{p}-ah-i" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        f'<path d="M1 1.5L7 4L1 6.5Z" fill="var(--info)"/></marker>'
        f'<marker id="{p}-ah-o" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        f'<path d="M1 1.5L7 4L1 6.5Z" fill="var(--ok)"/></marker>'
        f'<marker id="{p}-ah-t" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        f'<path d="M1 1.5L7 4L1 6.5Z" fill="var(--text-2)"/></marker>'
        f"{extra}"
        f"</defs>"
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="var(--surface)"/>'
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="url(#{p}-grid)"/>'
    )


def _seg_group(
    cid: str,
    aria: str,
    options: list[tuple[str, str]],
    current: str,
) -> str:
    safe_aria = html_lib.escape(aria, quote=True)
    btns = "".join(
        f'<button type="button" value="{html_lib.escape(v, quote=True)}" '
        f'data-val="{html_lib.escape(v, quote=True)}" '
        f'aria-pressed="{"true" if v == current else "false"}">{html_lib.escape(lbl)}</button>'
        for v, lbl in options
    )
    return f'<div id="{cid}" class="lk-seg" role="radiogroup" aria-label="{safe_aria}">{btns}</div>'


def _seg_group_extra(
    ctrl_id: str,
    aria_label: str,
    options: list[tuple[str, str]],
    active_val: str,
) -> str:
    btns = "".join(
        f'<button type="button" value="{val}" data-val="{val}" '
        f'aria-pressed="{"true" if val == active_val else "false"}">{label}</button>'
        for val, label in options
    )
    return (
        f'<div id="{ctrl_id}" class="lk-seg" role="radiogroup" '
        f'aria-label="{aria_label}">{btns}</div>'
    )


def _slider(
    ctrl_id: str,
    label_html: str,
    val_id: str,
    val_text: str,
    min_v: int | float,
    max_v: int | float,
    cur_v: int | float,
    aria_label: str,
    step: int | float = 1,
) -> str:
    return (
        f'<label for="{ctrl_id}">{label_html}: <strong id="{val_id}">{val_text}</strong>'
        f'<input id="{ctrl_id}" class="lk-slider" type="range" '
        f'min="{min_v}" max="{max_v}" step="{step}" value="{cur_v}" '
        f'aria-label="{aria_label}"></label>'
    )


def resolve_visualizer_id(engine: str) -> str:
    """Resolve Atlas logical engine alias to one of the 10 registered visualizers."""
    clean = str(engine or "").strip()
    if clean in {"html_kit_v2", "lucern_geom_v1"}:
        return "html"
    return clean or "html"


def _doc(
    *,
    register: str,
    title: str,
    subtitle: str,
    body_html: str,
    script_js: str,
    kit_id: str = "kit-v2",
    lang: str = "zh",
) -> str:
    safe_title = html_lib.escape(title, quote=True)
    safe_sub = html_lib.escape(subtitle, quote=True)
    safe_kit_id = html_lib.escape(kit_id, quote=True)
    reg = register if register in ("paper", "blueprint", "instrument", "editorial") else "paper"
    html_lang = "en" if str(lang or "").strip().lower().startswith("en") else "zh-CN"
    wrapped_body = body_html
    if '<details class="ve-notes"' not in wrapped_body:
        wrapped_body = _VE_CAP_RE.sub(
            lambda m: (
                f'<details class="ve-notes"><summary>查看要点说明</summary>{m.group(0)}</details>'
            ),
            wrapped_body,
            count=1,
        )
    return (
        f"<!doctype html>\n"
        f'<html lang="{html_lang}" data-register="{reg}" data-lucern-kit="v2">\n'
        f"<head>\n"
        f'<meta charset="UTF-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"<title>{safe_title}</title>\n"
        f"<style>{_SHARED_CSS}</style>\n"
        f"</head>\n"
        f'<body data-kit-id="{safe_kit_id}">\n'
        f'<main class="kit-card">\n'
        f'<header class="kit-head"><h1>{safe_title}</h1><p class="kit-sub">{safe_sub}</p></header>\n'
        f"{wrapped_body}\n"
        f"</main>\n"
        f"<script>{script_js}</script>\n"
        f"<script>{_BRIDGE_JS_EN if html_lang == 'en' else _BRIDGE_JS}</script>\n"
        f"</body>\n"
        f"</html>"
    )


def apply_kit_metadata_overrides(
    html: str,
    *,
    title_zh: str | None = None,
    subtitle_zh: str | None = None,
) -> str:
    """Apply validated ``title_zh`` / ``subtitle_zh`` overrides to rendered Kit v2 HTML & SVG."""
    out = html
    if isinstance(title_zh, str):
        clean_title = title_zh.replace("$", "").strip()
        if clean_title:
            safe_title = html_lib.escape(clean_title, quote=True)
            out = _HEAD_TITLE_RE.sub(lambda _m: f"<title>{safe_title}</title>", out, count=1)
            out = _HEADER_H1_RE.sub(lambda m: f"{m.group(1)}{safe_title}{m.group(2)}", out, count=1)
            out = _SVG_TITLE_RE.sub(lambda m: f"{m.group(1)}{safe_title}{m.group(2)}", out, count=1)
    if isinstance(subtitle_zh, str):
        clean_sub = subtitle_zh.replace("$", "").strip()
        if clean_sub:
            safe_sub = html_lib.escape(clean_sub, quote=True)
            out = _HEADER_SUB_RE.sub(lambda m: f"{m.group(1)}{safe_sub}{m.group(2)}", out, count=1)
    return out


__all__ = [
    "_BRIDGE_JS",
    "_JS_SEG_HELPER",
    "_SHARED_CSS",
    "_THEME_VARS_DARK",
    "_THEME_VARS_LIGHT",
    "_defs_4layer",
    "_defs_4layer_extra",
    "_doc",
    "_js_str",
    "_parse_flag",
    "_safe_float",
    "_safe_int",
    "_safe_str",
    "_seg_group",
    "_seg_group_extra",
    "_slider",
    "apply_kit_metadata_overrides",
    "resolve_visualizer_id",
]
