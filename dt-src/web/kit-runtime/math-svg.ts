import { createSvgEl, f1 } from "./core";

const SYMS: Record<string, string> = {};
const _sa = "alpha \u03b1 beta \u03b2 gamma \u03b3 delta \u03b4 theta \u03b8 phi \u03c6 varphi \u03c6 pi \u03c0 sigma \u03c3 mu \u03bc lambda \u03bb omega \u03c9 Delta \u0394 Omega \u03a9 angle \u2220 triangle \u25b3 perp \u22a5 parallel \u2225 cong \u2245 sim \u223c pm \u00b1 times \u00d7 cdot \u00b7 le \u2264 ge \u2265 ne \u2260 infty \u221e in \u2208 partial \u2202 nabla \u2207 <= \u2264 >= \u2265 != \u2260 -> \u2192".split(" ");
for (let i = 0; i < _sa.length; i += 2) SYMS[_sa[i]] = _sa[i + 1];
const isAl = (c = "") => /[A-Za-z]/.test(c);
export const replaceMathSymbols = (r: string) =>
  String(r ?? "").replace(/\\([A-Za-z]+)|\b([A-Za-z]{2,10})\b|<=|>=|!=|->/g, (m, a?: string, b?: string) => SYMS[a || b || m] ?? a ?? m);

type Tok = [number, string, string?];
function grp(s: string, st: number, o: string, c: string): [string, number] {
  if (s[st] !== o) { const m = s.slice(st).match(/^[A-Za-z0-9\u0080-\uffff]+/)?.[0] ?? ""; return [m, st + m.length]; }
  for (let i = st, d = 0; i < s.length; i++) if (s[i] === o) d++; else if (s[i] === c && !--d) return [s.slice(st + 1, i), i + 1];
  return [s.slice(st + 1), s.length];
}
function splitC(s: string): [string, string] | null {
  for (let i = 0, d = 0; i < s.length; i++) { const c = s[i]; if (c === "(" || c === "{") d++; else if (c === ")" || c === "}") d--; else if (c === "," && !d) return [s.slice(0, i).trim(), s.slice(i + 1).trim()]; }
  return null;
}
const fnAt = (s: string, i: number) => s.startsWith("frac(", i) ? 4 : s.startsWith("sqrt(", i) ? 5 : s.startsWith("vec(", i) ? 6 : 0;

function tokDisp(raw: string): Tok[] {
  const s = replaceMathSymbols(raw), out: Tok[] = [];
  for (let i = 0; i < s.length;) {
    const k = fnAt(s, i), ch = s[i];
    if (k && !isAl(s[i - 1]) && s[i - 1] !== "_") {
      const [ins, nx] = grp(s, i + (k === 6 ? 3 : 4), "(", ")"), p = k === 4 ? splitC(ins) : null;
      if (k !== 4 || p) { out.push(p ? [4, p[0], p[1]] : [k, ins]); i = nx; continue; }
    }
    if ((ch === "^" || ch === "_") && i + 1 < s.length) { const [b, nx] = grp(s, i + 1, "{", "}"); if (b) { out.push([ch === "^" ? 2 : 3, b]); i = nx; continue; } }
    if (isAl(ch) && !isAl(s[i - 1]) && !isAl(s[i + 1])) { out.push([1, ch]); i++; continue; }
    const pv = out[out.length - 1];
    if (pv && !pv[0]) pv[1] += ch; else out.push([0, ch]);
    i++;
  }
  return out;
}

export function renderMathSvgLabel(raw: string, x: number, y: number, opts?: { cls?: string; fill?: string; anchor?: string; fontSize?: number; lblKey?: string }): SVGTextElement {
  const sz = opts?.fontSize ?? 13, at: Record<string, string | number> = { x: f1(x), y: f1(y), "text-anchor": opts?.anchor ?? "middle", "font-size": f1(sz), fill: opts?.fill ?? "var(--text)", "dominant-baseline": "central" };
  if (opts?.cls) at.class = opts.cls;
  if (opts?.lblKey) at["data-lbl-key"] = opts.lblKey;
  const el = createSvgEl("text", at);
  let dy = 0;
  for (const [k, a, b] of tokDisp(String(raw ?? "").trim())) {
    const t: Record<string, string | number> = {};
    if (k === 2 || k === 3) { const tg = k === 2 ? -4.2 : 3.2; t["font-size"] = f1(sz * 0.72); t.dy = tg - dy; dy = tg; }
    else { if (dy) { t.dy = -dy; dy = 0; } if (k === 1 || k === 6) t.class = "lk-var"; }
    createSvgEl("tspan", t, el, false, k === 4 ? a + "/" + b : k === 5 ? "\u221a(" + a + ")" : k === 6 ? a + "\u20d7" : a);
  }
  return el;
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const TAGS = ["", "i", "sup", "sub"];
export const formatMathHtml = (raw: string): string =>
  tokDisp(raw).map(([k, a, b]) =>
    k < 4 ? (k ? "<" + TAGS[k] + ">" + esc(a) + "</" + TAGS[k] + ">" : esc(a))
    : k === 4 ? '<span class="lk-frac"><span class="lk-num">' + formatMathHtml(a) + '</span><span class="lk-den">' + formatMathHtml(b!) + "</span></span>"
    : k === 5 ? '\u221a<span class="lk-rad">' + formatMathHtml(a) + "</span>" : '<span class="lk-vec"><i>' + esc(a) + "</i></span>",
  ).join("");
