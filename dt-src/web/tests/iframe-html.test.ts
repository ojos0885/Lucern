import test from "node:test";
import assert from "node:assert/strict";

import {
  injectKaTeX,
  prepareIframeHtml,
  readHostIframeTheme,
  sanitizeIframeHtml,
} from "../lib/iframe-html";
import { escapeKatexLtInHtml, hasLucernKitOptIn } from "../lib/viz-kit";

function bridgeSource(): string {
  const prepared = prepareIframeHtml(
    "<!doctype html><html><head></head><body><main>content</main></body></html>",
  );
  const match = prepared.match(/<script data-dt-bridge>([\s\S]*?)<\/script>/);
  assert.ok(match, "prepared iframe HTML should contain the host bridge");
  return match[1];
}

test("iframe bridge measures current body content instead of historical viewport height", () => {
  const source = bridgeSource();

  assert.match(source, /body\.scrollHeight > 0/);
  assert.doesNotMatch(
    source,
    /Math\.max\(document\.documentElement\.scrollHeight/,
  );
});

test("iframe bridge observes layout and tab-content changes with coalescing", () => {
  const source = bridgeSource();

  assert.match(source, /new ResizeObserver\(scheduleHeightReport\)/);
  assert.match(source, /new MutationObserver\(scheduleHeightReport\)/);
  assert.match(source, /characterData: true/);
  assert.match(source, /childList: true/);
  assert.match(source, /subtree: true/);
  assert.match(source, /requestAnimationFrame\(run\)/);
});

test("iframe bridge injects initial theme tokens, color-scheme, and listens for dt:theme-change without overriding author backgrounds", () => {
  const prepared = prepareIframeHtml(
    "<!doctype html><html><head></head><body><main>content</main></body></html>",
    {
      mode: "dark",
      theme: "dark",
      bg: "#1a1918",
      fg: "#e8e4de",
      accent: "#d4734b",
      border: "#3a3634",
    },
  );
  assert.match(prepared, /<meta name="color-scheme" content="dark" data-dt-color-scheme>/);
  assert.match(prepared, /--dt-bg:#1a1918;--dt-fg:#e8e4de;--dt-accent:#d4734b;--dt-border:#3a3634/);
  assert.match(prepared, /:where\(html\[data-dt-theme-follow="true"\] body\)/);
  const source = bridgeSource();
  assert.match(source, /dt:theme-change/);
  assert.match(source, /detectAuthorBackground/);
});

test("historical non-kit HTML skips kit CSS/JS/defs/offline CSP while keeping backward compatibility", () => {
  const prepared = prepareIframeHtml(
    "<!doctype html><html><head><style>body{color:red}</style></head><body><main>legacy</main></body></html>",
  );
  assert.equal(hasLucernKitOptIn("<html><body></body></html>"), false);
  assert.doesNotMatch(prepared, /<style data-lucern-kit>/);
  assert.doesNotMatch(prepared, /<script data-lucern-kit>/);
  assert.doesNotMatch(prepared, /data-lucern-defs/);
  assert.doesNotMatch(prepared, /data-lucern-csp/);
  assert.match(prepared, /data-dt-theme-mode="light"/);
});

test("kit opt-in injects layered CSS before author style, deduped defs, kit JS with patches #5-#8, and offline CSP", () => {
  const src = [
    '<!doctype html><html lang="zh-CN" data-register="blueprint">',
    "<HEAD><STYLE>.custom{color:blue;content:'$&'}</STYLE></HEAD>",
    "<BODY>",
    '<svg><defs><marker id="ve-ah"></marker></defs></svg>',
    '<figure class="ve-steps" data-start="1"><script>var x="</body>$$";</script></figure>',
    "</BODY></HTML>",
  ].join("");
  const prepared = prepareIframeHtml(src, {
    mode: "dark",
    theme: "dark",
    bg: "#181614",
    fg: "#ede9e2",
    accent: "#e0834f",
    border: "#342f2a",
  });

  assert.match(prepared, /<html[^>]*data-dt-theme-mode="dark"/i);
  assert.match(prepared, /data-lucern-csp/);
  assert.match(prepared, /name="viewport"/);

  const kitStyleIdx = prepared.indexOf("<style data-lucern-kit>");
  const authorStyleIdx = prepared.indexOf("<STYLE>");
  assert.ok(kitStyleIdx !== -1 && authorStyleIdx !== -1 && kitStyleIdx < authorStyleIdx);

  // ve-ah already existed in document so dedupe omits it, while ve-node is injected
  assert.match(prepared, /id="ve-node"/);
  assert.equal((prepared.match(/id="ve-ah"/g) || []).length, 1);

  // $& and $$ in author script/style survived intact
  assert.ok(prepared.includes("content:'$&'"));
  assert.ok(prepared.includes('var x="</body>$$";'));

  // Bridge and kit JS were placed before the LAST </BODY>, not inside var x="</body>"
  const scriptLiteralIdx = prepared.indexOf('var x="</body>$$";');
  const bridgeIdx = prepared.indexOf("<script data-dt-bridge>");
  assert.ok(bridgeIdx > scriptLiteralIdx);

  // Patches #5, #6, #7, #8 present in kit assets
  assert.match(prepared, /anyValid/);
  assert.match(prepared, /closest\("\.ve-player"\)/);
  assert.match(prepared, /:not\(\[stroke-dasharray\]\)/);
  assert.match(prepared, /getAttribute\("data-start"\)/);
});

test("sanitizeIframeHtml strips unquoted/entity javascript:, vbscript:, data:text/html, meta refresh, base, and kit CDNs", () => {
  const dirty = [
    '<a href=javascript:alert(1)>a</a>',
    '<a href="&#106;avascript:alert(2)">b</a>',
    '<a href="vbscript:msgbox(1)">c</a>',
    '<iframe src="data:text/html,<script>1</script>"></iframe>',
    '<a href="https://ok.example" target=_top>t</a>',
    '<meta http-equiv="refresh" content="0;url=https://evil.test">',
    '<base href="https://evil.test/">',
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter">',
    '<script src="https://cdn.jsdelivr.net/npm/foo.js"></script>',
  ].join("");
  const cleaned = sanitizeIframeHtml(dirty, true);
  assert.doesNotMatch(cleaned, /javascript:/i);
  assert.doesNotMatch(cleaned, /&#106;avascript:/i);
  assert.doesNotMatch(cleaned, /vbscript:/i);
  assert.doesNotMatch(cleaned, /data:text\/html/i);
  assert.doesNotMatch(cleaned, /target=_top/i);
  assert.match(cleaned, /target="_self"/);
  assert.doesNotMatch(cleaned, /http-equiv="refresh"/i);
  assert.doesNotMatch(cleaned, /<base\b/i);
  assert.doesNotMatch(cleaned, /fonts\.googleapis\.com/i);
  assert.doesNotMatch(cleaned, /cdn\.jsdelivr\.net/i);
});

test("readHostIframeTheme returns Night Study constants synchronously on forced dark mode", () => {
  const dark = readHostIframeTheme("dark");
  assert.equal(dark.mode, "dark");
  assert.equal(dark.bg, "#181614");
  assert.equal(dark.fg, "#ede9e2");
  assert.equal(dark.accent, "#e0834f");
  assert.equal(dark.border, "#342f2a");
  assert.equal(dark.surface, "#211e1b");
});

test("escapeKatexLtInHtml escapes raw <letter in math spans without touching HTML tags, attributes, scripts, or currency", () => {
  const raw = [
    "<p>$0 <t < T$ and $x<n$ and $y>0$</p>",
    "<p>$$P(X<x)$$ and \\(a<b\\)</p>",
    "<p>Costs $5 to $10</p>",
    '<div data-expr="$x<n$"><span>$x$</span></div>',
    "<script>if (a<b && $x) {}</script>",
  ].join("\n");
  const escaped = escapeKatexLtInHtml(raw);
  assert.ok(escaped.includes("$0 &lt;t < T$"));
  assert.ok(escaped.includes("$x&lt;n$ and $y>0$"));
  assert.ok(escaped.includes("$$P(X&lt;x)$$"));
  assert.ok(escaped.includes("\\(a&lt;b\\)"));
  assert.ok(escaped.includes("Costs $5 to $10"));
  assert.ok(escaped.includes('data-expr="$x<n$"'));
  assert.ok(escaped.includes("<span>$x$</span>"));
  assert.ok(escaped.includes("if (a<b && $x)"));
});

test("sanitizeIframeHtml blocks named entities, slash-separated attrs, action/xlink:href, obfuscated refresh, and protocol-relative CDN scripts", () => {
  const dirty = [
    '<!doctype html><html data-register="paper"><body>',
    '<a href="javascript&colon;alert(1)">colon</a>',
    '<a href="java&Tab;script&NewLine;&colon;alert(2)">tab</a>',
    '<a/href=javascript:alert(3)>slash</a>',
    '<form action="javascript:alert(4)"><button>go</button></form>',
    '<svg><a xlink:href="javascript:alert(5)"><text>x</text></a></svg>',
    '<a title="a/href=javascript:safe" href="https://ok.example">ok</a>',
    '<meta http-equiv=" refresh " content="0;url=https://evil.test">',
    '<meta http-equiv="&#x72;efresh" content="0;url=https://evil.test">',
    '<script src="https://cdn.jsdelivr.net/npm/x.js">/*hi*/</script>',
    '<script src="//cdn.jsdelivr.net/npm/y.js"></script>',
    "</body></html>",
  ].join("");

  const cleaned = sanitizeIframeHtml(dirty, true);
  assert.doesNotMatch(cleaned, /javascript&colon;/i);
  assert.doesNotMatch(cleaned, /java&Tab;script/i);
  assert.doesNotMatch(cleaned, /javascript:alert/i);
  assert.ok(cleaned.includes("<a>slash</a>"));
  assert.doesNotMatch(cleaned, /action="javascript:/i);
  assert.doesNotMatch(cleaned, /xlink:href="javascript:/i);
  assert.doesNotMatch(cleaned, /http-equiv=/i);
  assert.doesNotMatch(cleaned, /cdn\.jsdelivr\.net/i);
  assert.ok(cleaned.includes('title="a/href=javascript:safe"'));
  assert.ok(cleaned.includes('href="https://ok.example"'));
});

test("prepareIframeHtml masks comments and raw-text script/style literals before injecting head/kit/bridge tags", () => {
  const noTrailingBody =
    '<!doctype html><html data-register="paper"><head></head><body><script>const t="</body>";</script></html>';
  const outNoBody = prepareIframeHtml(noTrailingBody);
  assert.ok(outNoBody.includes('const t="</body>";</script>'));
  assert.ok(
    outNoBody.indexOf("<script data-dt-bridge>") > outNoBody.indexOf('const t="</body>";</script>'),
  );

  const trailingComment =
    '<!doctype html><html data-register="paper"><head></head><body><p>ok</p></body><!-- </body> --></html>';
  const outComment = prepareIframeHtml(trailingComment);
  assert.ok(outComment.includes("<!-- </body> -->"));
  assert.ok(
    outComment.indexOf("<script data-dt-bridge>") < outComment.indexOf("<!-- </body> -->"),
  );

  const commentedHead =
    '<!doctype html><!-- <head></head> --><html data-register="paper"><head></head><body><p>ok</p></body></html>';
  const outHead = prepareIframeHtml(commentedHead);
  assert.ok(outHead.includes("<!-- <head></head> -->"));
  assert.ok(outHead.indexOf("data-lucern-csp") > outHead.indexOf("<!-- <head></head> -->"));
});

test("escapeKatexLtInHtml matches Python Rule 1 parity on backslash counts, escaped \\$$ inside $$...$$, and \\\\<t", () => {
  assert.equal(escapeKatexLtInHtml("<p>\\\\$$a<b$$</p>"), "<p>\\\\$$a&lt;b$$</p>");
  assert.equal(escapeKatexLtInHtml("<p>$$a<b\\\\$$</p>"), "<p>$$a&lt;b\\\\$$</p>");
  assert.equal(escapeKatexLtInHtml("<p>\\\\\\[a<b\\\\\\]</p>"), "<p>\\\\\\[a&lt;b\\\\\\]</p>");
  assert.equal(escapeKatexLtInHtml("<p>$$a<b\\$$c<d$$</p>"), "<p>$$a&lt;b\\$$c&lt;d$$</p>");
  assert.equal(escapeKatexLtInHtml("<p>$$a \\\\<t$$</p>"), "<p>$$a \\\\&lt;t$$</p>");
  assert.equal(escapeKatexLtInHtml("<p>$$a \\<t$$</p>"), "<p>$$a \\<t$$</p>");
});

test("sanitizeIframeHtml handles unquoted < and quote in attrs, duplicate http-equiv, and quote-aware CDN stripping", () => {
  const unquotedLt = sanitizeIframeHtml(
    '<div data-x=1<2></div><a href="javascript:alert(1)">click</a>' +
      '<a href=javascript:alert(1)<x>click2</a>' +
      '<div data-x=1"><a href="javascript:alert(1)">click3</a>' +
      '<div data-x=1<2></div><meta http-equiv="refresh" content="0;url=https://evil.test">',
    true,
  );
  assert.doesNotMatch(unquotedLt, /javascript:/i);
  assert.doesNotMatch(unquotedLt, /http-equiv=/i);
  assert.ok(unquotedLt.includes("<a>click</a>"));
  assert.ok(unquotedLt.includes("<a>click2</a>"));
  assert.ok(unquotedLt.includes("<a>click3</a>"));

  const dupHttpEquiv = sanitizeIframeHtml(
    '<meta http-equiv="refresh" http-equiv="x" content="0;url=https://evil.test"><p>ok</p>',
    true,
  );
  assert.doesNotMatch(dupHttpEquiv, /http-equiv=/i);
  assert.equal(dupHttpEquiv, "<p>ok</p>");

  const cdnBypassProbes = sanitizeIframeHtml(
    '<!doctype html><html data-register="paper"><head>' +
      '<link data-x=">" rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter">' +
      '</head><body>' +
      '<script data-x=">" src="https://cdn.jsdelivr.net/npm/x.js"></script>' +
      '<script src="https://cdn.jsdelivr.net/npm/y.js"></script foo>' +
      '<script>const keep = "<link href=https://fonts.googleapis.com/x>";</script>' +
      "</body></html>",
    true,
  );
  assert.doesNotMatch(cdnBypassProbes, /cdn\.jsdelivr\.net\/npm\/[xy]\.js/i);
  assert.doesNotMatch(cdnBypassProbes, /css2\?family=Inter/i);
  assert.ok(cdnBypassProbes.includes('const keep = "<link href=https://fonts.googleapis.com/x>";'));
});

test("prepareIframeHtml masks <script/> non-void raw-text and unquoted < script tags before kit/bridge injection", () => {
  const selfClosingScript =
    '<!doctype html><html data-register="paper"><head></head><body><script/>const t="</body>";</script></html>';
  const outSelfClose = prepareIframeHtml(selfClosingScript);
  assert.ok(outSelfClose.includes('const t="</body>";</script>'));
  assert.ok(
    outSelfClose.indexOf("<script data-lucern-kit>") > outSelfClose.indexOf('const t="</body>";</script>'),
  );
  assert.ok(
    outSelfClose.indexOf("<script data-dt-bridge>") > outSelfClose.indexOf('const t="</body>";</script>'),
  );

  const unquotedLtScript =
    '<!doctype html><html data-register="paper"><head></head><body><script data-x=1<2>const t="</body>";</script></html>';
  const outUnquoted = prepareIframeHtml(unquotedLtScript);
  assert.ok(outUnquoted.includes('const t="</body>";</script>'));
  assert.ok(
    outUnquoted.indexOf("<script data-dt-bridge>") > outUnquoted.indexOf('const t="</body>";</script>'),
  );
});

test("escapeKatexLtInHtml single-pass masker ignores <!-- inside <script> and <pre>", () => {
  assert.equal(
    escapeKatexLtInHtml('<script>var a="<!--";</script><p>$x<n$</p><script>var b="-->";</script>'),
    '<script>var a="<!--";</script><p>$x&lt;n$</p><script>var b="-->";</script>',
  );
  assert.equal(
    escapeKatexLtInHtml("<pre><!--</pre><p>$x<n$</p><pre>--></pre>"),
    "<pre><!--</pre><p>$x&lt;n$</p><pre>--></pre>",
  );
});

test("sanitizeIframeHtml, prepareIframeHtml, and escapeKatexLtInHtml handle HTML5 abrupt and bang comments", () => {
  for (const comment of ["<!-->", "<!--->", "<!-- --!>", "<!-- note --!>"]) {
    const dirty =
      `${comment}<a href="javascript:alert(1)">click</a>` +
      '<meta http-equiv="refresh" content="0;url=https://evil.test">' +
      '<base href="https://evil.test/">' +
      '<script src="https://cdn.jsdelivr.net/npm/x.js"></script>';
    const cleaned = sanitizeIframeHtml(dirty, true);
    assert.doesNotMatch(cleaned, /javascript:/i);
    assert.doesNotMatch(cleaned, /http-equiv=/i);
    assert.doesNotMatch(cleaned, /<base\b/i);
    assert.doesNotMatch(cleaned, /cdn\.jsdelivr\.net/i);
    assert.ok(cleaned.includes("<a>click</a>"));

    const doc = `<!doctype html><html data-register="paper">${comment}<head></head><body><p>hi</p></body></html>`;
    const prepared = prepareIframeHtml(doc);
    const headOpen = prepared.indexOf("<head>");
    const headClose = prepared.indexOf("</head>");
    const cspIdx = prepared.indexOf("data-lucern-csp");
    assert.ok(headOpen !== -1 && headClose !== -1 && cspIdx > headOpen && cspIdx < headClose);

    assert.equal(escapeKatexLtInHtml(`${comment}<p>$x<n$</p>`), `${comment}<p>$x&lt;n$</p>`);
  }

  // Bang comment containing math/head must remain masked
  assert.equal(escapeKatexLtInHtml("<!-- $x<n$ --!><p>ok</p>"), "<!-- $x<n$ --!><p>ok</p>");
});

test("sanitizeIframeHtml strips named-entity obfuscated data:text/html and CDN URLs (&sol;, &period;, etc.)", () => {
  const dirty = [
    '<!doctype html><html data-register="paper"><head>',
    '<link rel="stylesheet" href="https://fonts&period;googleapis&period;com/css2?family=Inter">',
    '<link rel="stylesheet" href="https&colon;&sol;&sol;fonts&period;gstatic&period;com&sol;s&sol;x.woff2">',
    "</head><body>",
    '<iframe src="data:text&sol;html,<script>alert(1)</script>"></iframe>',
    '<a href="data&colon;text&sol;html&semi;charset=utf-8&comma;&lt;script&gt;alert(2)&lt;&sol;script&gt;">link</a>',
    '<script src="https:&sol;&sol;cdn.jsdelivr.net/npm/x.js"></script>',
    '<script src="&sol;&sol;unpkg&period;com&sol;pkg@1.0.0"></script>',
    "</body></html>",
  ].join("");

  const cleaned = sanitizeIframeHtml(dirty, true);
  assert.doesNotMatch(cleaned, /data:text/i);
  assert.doesNotMatch(cleaned, /data&colon;text/i);
  assert.ok(cleaned.includes("<iframe></iframe>"));
  assert.ok(cleaned.includes("<a>link</a>"));
  assert.doesNotMatch(cleaned, /googleapis/i);
  assert.doesNotMatch(cleaned, /gstatic/i);
  assert.doesNotMatch(cleaned, /jsdelivr/i);
  assert.doesNotMatch(cleaned, /unpkg/i);
});

test("injectKaTeX and prepareIframeHtml mask script/style/comment/attr literals before stripping KaTeX or color-scheme tags (#3437)", () => {
  const scriptLiteral =
    'const sample = \'<script src="https://cdn.example/katex.min.js"><\\/script><link href="https://cdn.example/katex.min.css"><meta name="color-scheme" content="dark">\';';
  const html = [
    "<!doctype html><html><head>",
    '<script src="https://cdn.example/katex.min.js"></script>',
    '<link rel="stylesheet" href="https://cdn.example/katex.min.css">',
    '<meta name="color-scheme" content="dark">',
    "</head><body>",
    `<script>${scriptLiteral}</script>`,
    '<div title=\'<meta name="color-scheme" content="dark"><link href="https://cdn.example/katex.min.css">\'></div>',
    '<!-- <meta name="color-scheme" content="dark"> -->',
    "</body></html>",
  ].join("\n");

  const withKatex = injectKaTeX(html, "<style data-dt-katex></style>");
  assert.ok(withKatex.includes(scriptLiteral));
  assert.ok(withKatex.includes('title=\'<meta name="color-scheme" content="dark"><link href="https://cdn.example/katex.min.css">\''));
  // Real top-level external KaTeX tags in <head> were stripped
  assert.doesNotMatch(
    withKatex.slice(0, withKatex.indexOf("<body>")),
    /cdn\.example\/katex/i,
  );

  const prepared = prepareIframeHtml(html);
  assert.ok(prepared.includes(scriptLiteral));
  assert.ok(prepared.includes('<!-- <meta name="color-scheme" content="dark"> -->'));
  assert.ok(prepared.includes('title=\'<meta name="color-scheme" content="dark"><link href="https://cdn.example/katex.min.css">\''));
  assert.equal(
    (prepared.slice(0, prepared.indexOf("<body>")).match(/name="color-scheme"/gi) ?? []).length,
    1,
  );
});

test("sanitizeIframeHtml preserves attribute-like literals in scripts, text, styles, and comments (#3437)", () => {
  const input = [
    '<script>const label = " target=_top ";</script>',
    '<p title=" target=_parent "> target=_top </p>',
    '<style>a::after {content:" target=_parent "}</style>',
    '<!-- <a target="_top"> -->',
  ].join("\n");
  assert.equal(sanitizeIframeHtml(input), input);
});

test("injectKaTeX and injectThemeHead handle quoted attributes containing '>' without corrupting HTML", () => {
  const katexHtml = [
    "<!doctype html><html><head>",
    '<script data-expr="x > y" src="https://cdn.example/katex.min.js"></script>',
    '<link rel="stylesheet" href="https://cdn.example/katex.min.css" title="1 > 0">',
    "</head><body><main>ok</main></body></html>",
  ].join("\n");
  const injected = injectKaTeX(katexHtml, "<style data-dt-katex></style>");
  const head = injected.slice(0, injected.indexOf("<body>"));
  assert.doesNotMatch(head, /cdn\.example\/katex/i);
  assert.doesNotMatch(head, /0">/);
  assert.ok(head.includes("<style data-dt-katex></style>"));

  const metaHtml = [
    "<!doctype html><html><head>",
    '<meta name="color-scheme" title="a > b" content="dark">',
    '<meta title="c > d" name="color-scheme" content="dark">',
    '<meta title="e > f" name="viewport" content="width=device-width, initial-scale=1">',
    "</head><body><main>ok</main></body></html>",
  ].join("\n");
  const prepared = prepareIframeHtml(metaHtml);
  const preparedHead = prepared.slice(0, prepared.indexOf("<body>"));
  assert.doesNotMatch(preparedHead, /b"\s+content="dark"/);
  assert.doesNotMatch(preparedHead, /title="c > d"/);
  assert.equal((preparedHead.match(/name="color-scheme"/gi) ?? []).length, 1);
  assert.equal((preparedHead.match(/name="viewport"/gi) ?? []).length, 1);
});
