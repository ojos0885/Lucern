import { getUtf8ByteLength, KIT_MAX_HTML_BYTES } from "@/lib/viz-kit";

const WB_KIT_ENHANCE_MARKER = "<!--wb-p0b-kit-v1-->";

const WB_KIT_COMPACT_CSS = [
  "<style data-wb-p0b='1'>",
  "html,body{box-sizing:border-box;overflow-x:hidden;scroll-padding-top:16px}",
  "body{margin:0;padding:8px 10px 14px !important}",
  ".kit-card{gap:6px !important;padding-bottom:10px !important}",
  ".kit-head h1{font-size:14px !important;margin-bottom:1px !important}",
  ".kit-sub{font-size:12px !important;line-height:1.35 !important}",
  ".ctrl-bar{padding:6px 8px !important;row-gap:4px !important;column-gap:8px !important}",
  ".lk-kpi-bar,.readout{row-gap:4px !important;column-gap:6px !important}",
  ".kit-card svg{max-height:285px;width:100%;height:auto;display:block;margin:0 auto}",
  "figcaption,.ve-cap{margin-top:4px !important;padding-bottom:6px !important;line-height:1.4 !important}",
  ".wb-sub-run{display:inline}",
  ".wb-sub-run sub,.lk-kpi sub,.pill sub,.lk-pill sub,.lk-badge sub,.readout sub,figcaption sub,.ve-cap sub,.ctrl-bar sub{font-size:0.74em;line-height:1;vertical-align:baseline;position:relative;bottom:-0.24em}",
  ".wb-sub-run sup,.lk-kpi sup,.pill sup,.lk-pill sup,.lk-badge sup,.readout sup,figcaption sup,.ve-cap sup,.ctrl-bar sup{font-size:0.74em;line-height:1;vertical-align:baseline;position:relative;top:-0.36em}",
  "</style>",
].join("");

// Note: Intentionally contains ZERO "$" characters and ZERO "http(s)://" URLs so it
// satisfies both backend _passes_kit_html_guard and sandboxed KitFrame CSP guards.
const WB_KIT_SUBSCRIPT_JS = [
  "<script data-wb-p0b='1'>(function(){",
  "var SEL='.lk-kpi,.pill,.lk-pill,.lk-badge,.readout,figcaption,.ve-cap,.ctrl-bar label,.lk3d-labels';",
  "var RE=/(^|[^A-Za-z0-9_])([A-Za-z\\u0391-\\u03C9\\u0394]+)_(\\{[^}]+\\}|[\\u4e00-\\u9fff]{1,3}|[A-Za-z0-9\\u0391-\\u03C9]{1,3})(?![A-Za-z0-9_])/g;",
  "var SKIP={SUB:1,SUP:1,SCRIPT:1,STYLE:1,CODE:1,PRE:1,TEXTAREA:1,INPUT:1};",
  "var RUN={SUB:1,SUP:1,I:1,EM:1,VAR:1,SMALL:1};",
  "var busy=false;",
  "function isRunNode(n){",
  "if(!n)return false;",
  "if(n.nodeType===3)return true;",
  "if(n.nodeType===1&&(RUN[n.tagName]||(n.tagName==='SPAN'&&n.className==='wb-sub-run')))return true;",
  "return false;",
  "}",
  "function fmtNode(tn){",
  "var s=tn.nodeValue;if(!s||s.indexOf('_')<0)return;",
  "RE.lastIndex=0;var m=RE.exec(s);if(!m)return;",
  "var inRun=tn.parentNode&&tn.parentNode.className==='wb-sub-run';",
  "var wrap=inRun?document.createDocumentFragment():document.createElement('span');",
  "if(!inRun)wrap.className='wb-sub-run';var last=0;",
  "RE.lastIndex=0;",
  "while((m=RE.exec(s))!==null){",
  "var pre=m[1]||'',base=m[2],sub=m[3];",
  "if(sub.charAt(0)==='{'&&sub.charAt(sub.length-1)==='}')sub=sub.slice(1,-1);",
  "var start=m.index+pre.length;",
  "if(start>last)wrap.appendChild(document.createTextNode(s.slice(last,start)));",
  "wrap.appendChild(document.createTextNode(base));",
  "var el=document.createElement('sub');el.textContent=sub;wrap.appendChild(el);",
  "last=m.index+m[0].length;",
  "}",
  "if(last<s.length)wrap.appendChild(document.createTextNode(s.slice(last)));",
  "if(tn.parentNode)tn.parentNode.replaceChild(wrap,tn);",
  "}",
  "function grpInlineSubs(root){",
  "if(!root||!root.childNodes||root.className==='wb-sub-run')return;",
  "var nodes=[];for(var i=0;i<root.childNodes.length;i++)nodes.push(root.childNodes[i]);",
  "var idx=0;",
  "while(idx<nodes.length){",
  "if(!isRunNode(nodes[idx])){idx++;continue;}",
  "var start=idx,hasScript=false;",
  "while(idx<nodes.length&&isRunNode(nodes[idx])){",
  "var cur=nodes[idx];",
  "if(cur.nodeType===1&&(cur.tagName==='SUB'||cur.tagName==='SUP'))hasScript=true;",
  "idx++;",
  "}",
  "if(!hasScript)continue;",
  "var s=start,e=idx;",
  "while(s<e&&nodes[s].nodeType===3&&!/\\S/.test(nodes[s].nodeValue||''))s++;",
  "while(e>s&&nodes[e-1].nodeType===3&&!/\\S/.test(nodes[e-1].nodeValue||''))e--;",
  "if(e<=s)continue;",
  "if(e-s===1&&nodes[s].nodeType===1&&nodes[s].className==='wb-sub-run')continue;",
  "var sp=document.createElement('span');sp.className='wb-sub-run';",
  "root.insertBefore(sp,nodes[s]);",
  "for(var k=s;k<e;k++){var nd=nodes[k];if(nd.nodeType===1&&nd.className==='wb-sub-run'){while(nd.firstChild)sp.appendChild(nd.firstChild);root.removeChild(nd);}else sp.appendChild(nd);}",
  "}",
  "}",
  "function scanEl(root){",
  "if(!root||SKIP[root.tagName])return;",
  "grpInlineSubs(root);",
  "var w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,null);",
  "var list=[],cur;",
  "while((cur=w.nextNode())){if(cur.parentNode&&!SKIP[cur.parentNode.tagName])list.push(cur);}",
  "for(var i=0;i<list.length;i++)fmtNode(list[i]);",
  "}",
  "function run(){if(busy)return;busy=true;try{",
  "var els=document.querySelectorAll(SEL);for(var i=0;i<els.length;i++)scanEl(els[i]);",
  "}finally{busy=false;}}",
  "if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',run);}",
  "run();",
  "if(typeof MutationObserver!=='undefined'&&document.body){",
  "new MutationObserver(function(){if(!busy)run();}).observe(document.body,{childList:true,subtree:true,characterData:true});",
  "}",
  "function pinTop(ev){var t=ev&&ev.target;if(!t||t.tagName!=='INPUT'||t.type!=='range')return;if(document.documentElement.scrollHeight<=window.innerHeight+36){window.scrollTo(0,0);requestAnimationFrame(function(){window.scrollTo(0,0);});}}",
  "document.addEventListener('pointerdown',pinTop,true);document.addEventListener('focusin',pinTop,true);",
  "})();</script>",
].join("");

const BARE_SUBSCRIPT_TOKEN_RE =
  /(^|[^A-Za-z0-9_])([A-Za-z\u0391-\u03C9\u0394]+)_(\{[^}]+\}|[\u4e00-\u9fff]{1,3}|[A-Za-z0-9\u0391-\u03C9]{1,3})(?![A-Za-z0-9_])/g;

/**
 * Formats bare subscript tokens like ``k_割``, ``x_0``, ``R_外`` into HTML ``<sub>`` segments
 * (useful for unit tests and lightweight KPI label rendering).
 */
export function formatBareSubscriptsToHtml(raw: string): string {
  return (raw || "").replace(
    BARE_SUBSCRIPT_TOKEN_RE,
    (_m, pre: string, base: string, sub: string) => {
      const cleanSub =
        sub.startsWith("{") && sub.endsWith("}") ? sub.slice(1, -1) : sub;
      return `${pre}${base}<sub>${cleanSub}</sub>`;
    },
  );
}

/**
 * Idempotently enriches whiteboard KitLab HTML with:
 * 1) 1440x900 pinned-rail compact layout + bottom padding (anti-clipping),
 * 2) live ``<sub>`` formatting for KPI/caption bare underscores (e.g. ``k_割``, ``x_0``, ``R_外``).
 * Preserves ``< 65,536`` B and zero ``$`` / external URL invariants.
 */
export function enhanceWhiteboardKitHtml(html: string): string {
  if (!html || !html.trim() || html.includes(WB_KIT_ENHANCE_MARKER)) {
    return html;
  }
  let enhanced = html;
  if (enhanced.includes("</head>")) {
    enhanced = enhanced.replace(
      "</head>",
      `${WB_KIT_ENHANCE_MARKER}${WB_KIT_COMPACT_CSS}</head>`,
    );
  } else {
    enhanced = `${WB_KIT_ENHANCE_MARKER}${WB_KIT_COMPACT_CSS}${enhanced}`;
  }
  if (enhanced.includes("</body>")) {
    enhanced = enhanced.replace("</body>", `${WB_KIT_SUBSCRIPT_JS}</body>`);
  } else {
    enhanced = `${enhanced}${WB_KIT_SUBSCRIPT_JS}`;
  }

  if (getUtf8ByteLength(enhanced) < KIT_MAX_HTML_BYTES) {
    return enhanced;
  }
  return html;
}
