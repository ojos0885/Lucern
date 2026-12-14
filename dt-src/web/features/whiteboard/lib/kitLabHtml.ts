import { getUtf8ByteLength, KIT_MAX_HTML_BYTES } from "@/lib/viz-kit";

const WB_KIT_ENHANCE_MARKER = "<!--wb-p0b-kit-v1-->";

const WB_KIT_COMPACT_CSS = [
  "<style data-wb-p0b='1'>",
  "html,body{box-sizing:border-box}",
  "body{margin:0;padding-bottom:20px !important}",
  ".kit-card{padding-bottom:14px !important}",
  ".kit-card svg{max-height:330px;width:100%;height:auto;display:block;margin:0 auto}",
  ".ctrl-bar,.lk-kpi-bar{row-gap:4px !important;column-gap:6px !important}",
  "figcaption,.ve-cap{margin-top:6px !important;padding-bottom:8px !important;line-height:1.45 !important}",
  ".lk-kpi sub,.pill sub,.readout sub,figcaption sub,.ve-cap sub,.ctrl-bar sub{font-size:0.74em;line-height:0;vertical-align:sub}",
  "</style>",
].join("");

// Note: Intentionally contains ZERO "$" characters and ZERO "http(s)://" URLs so it
// satisfies both backend _passes_kit_html_guard and sandboxed KitFrame CSP guards.
const WB_KIT_SUBSCRIPT_JS = [
  "<script data-wb-p0b='1'>(function(){",
  "var SEL='.lk-kpi,.pill,.readout,figcaption,.ve-cap,.ctrl-bar label';",
  "var RE=/(^|[^A-Za-z0-9_])([A-Za-z\\u0391-\\u03C9\\u0394]+)_(\\{[^}]+\\}|[\\u4e00-\\u9fff]{1,3}|[A-Za-z0-9]{1,3})(?![A-Za-z0-9_])/g;",
  "var SKIP={SUB:1,SUP:1,SCRIPT:1,STYLE:1,CODE:1,PRE:1,TEXTAREA:1,INPUT:1};",
  "var busy=false;",
  "function fmtNode(tn){",
  "var s=tn.nodeValue;if(!s||s.indexOf('_')<0)return;",
  "RE.lastIndex=0;var m=RE.exec(s);if(!m)return;",
  "var frag=document.createDocumentFragment(),last=0;",
  "RE.lastIndex=0;",
  "while((m=RE.exec(s))!==null){",
  "var pre=m[1]||'',base=m[2],sub=m[3];",
  "if(sub.charAt(0)==='{'&&sub.charAt(sub.length-1)==='}')sub=sub.slice(1,-1);",
  "var start=m.index+pre.length;",
  "if(start>last)frag.appendChild(document.createTextNode(s.slice(last,start)));",
  "frag.appendChild(document.createTextNode(base));",
  "var el=document.createElement('sub');el.textContent=sub;frag.appendChild(el);",
  "last=m.index+m[0].length;",
  "}",
  "if(last<s.length)frag.appendChild(document.createTextNode(s.slice(last)));",
  "if(tn.parentNode)tn.parentNode.replaceChild(frag,tn);",
  "}",
  "function scanEl(root){",
  "if(!root||SKIP[root.tagName])return;",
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
  "})();</script>",
].join("");

const BARE_SUBSCRIPT_TOKEN_RE =
  /(^|[^A-Za-z0-9_])([A-Za-z\u0391-\u03C9\u0394]+)_(\{[^}]+\}|[\u4e00-\u9fff]{1,3}|[A-Za-z0-9]{1,3})(?![A-Za-z0-9_])/g;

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
