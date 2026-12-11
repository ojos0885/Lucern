import { compileScalarMathExprFast, type CompiledMathFn } from "../lib/math-expr-core";
import { ab, at2, cacheSvgTextWidths, cs, hy, mn, mx, PI, placeLabels, sn, sq, type LabelAnchorInput, type PlacedLabel, type Segment2D } from "./label-placer";
import { renderMathSvgLabel, replaceMathSymbols } from "./math-svg";

export type GeomEngineKind = "euclid2d" | "analytic2d" | "spatial3d";
export type SemanticTone = "ink" | "muted" | "accent" | "info" | "ok" | "warn" | "risk";
export type CompareOp = "lt" | "le" | "gt" | "ge" | "eq" | "ne";
export type ParamRole = "given" | "free_symbolic" | "unknown_target" | "range_param";

export interface ParamOptionSpec { value: string; label_zh: string; label_en?: string; }
export interface ParamSpec {
  name: string; label_zh: string; label_en?: string; kind: "float" | "int" | "enum" | "bool";
  min?: number; max?: number; step?: number; options?: ParamOptionSpec[]; initial: number | string | boolean;
  snap_targets?: number[]; unit?: string; role?: ParamRole; witness_init?: number | string | boolean;
}
export interface GeomNodeBase {
  id: string; op: string; label?: string; hidden?: boolean; tone?: SemanticTone;
  stroke_w?: number; dashed?: boolean; fill_alpha?: number; byrne_ref?: string; [key: string]: unknown;
}
export interface MarkSpec {
  id: string; kind: "right_angle" | "angle_arc" | "tick" | "parallel_arrow" | "measure_seg";
  a: string; b?: string; vertex?: string; c?: string; size_px?: number; arcs?: 1 | 2 | 3; count?: 1 | 2 | 3;
  prefix?: string; value_expr?: string; precision?: number; unit?: string; tone?: SemanticTone; byrne_ref?: string;
}
export interface AuxiliaryStep { step_index: number; node_ids: string[]; mark_ids?: string[]; reason_zh: string; reason_en?: string; }
export interface ReadoutSpec {
  id: string; label_zh: string; label_en?: string; expr: string; precision?: number; unit?: string;
  fallback_zh?: string; skip_if_undefined?: string[]; byrne_ref?: string; tone?: SemanticTone; mask_unknown?: boolean;
}
export interface PresetSpec { id: string; label_zh: string; label_en?: string; values: Record<string, number | string | boolean>; misconception_code?: string; note_zh?: string; }
export interface BranchSpec { id: string; label_zh: string; label_en?: string; condition_zh?: string; values: Record<string, number | string | boolean>; note_zh?: string; }
export interface WitnessSpec { id: string; label_zh: string; label_en?: string; values?: Record<string, number | string | boolean>; node_overrides?: Record<string, Record<string, unknown>>; note_zh?: string; }
export interface BreakPremiseSpec { id: string; label_zh: string; label_en?: string; values?: Record<string, number | string | boolean>; node_overrides?: Record<string, Record<string, unknown>>; counterexample_zh: string; }
export interface ChallengeSpec { prompt_zh: string; prompt_en?: string; lhs_expr: string; op: CompareOp; rhs_expr: string; tol?: number; hint_zh: string; success_zh: string; mutates_mastery: false; }
export interface DisplayConfig { label_mode?: "symbolic" | "numeric" | "hybrid"; hide_axes_ticks?: boolean; is_intuition_diagram?: boolean; proof_bridge_zh?: string; proof_bridge_en?: string; }
export interface ViewportSpec {
  width: number; height: number; bounds?: [number, number, number, number]; padding_px?: number; show_grid?: boolean; show_axes?: boolean;
  projection?: "oblique_cavalier" | "ortho" | "perspective";
  camera?: { yaw_deg?: number; pitch_deg?: number; distance?: number }; world_box?: number[] | number;
}
export interface LucernGeomSceneV1 {
  schema_version: "lucern.geom.v1"; scene_id: string; engine: GeomEngineKind; register?: "blueprint" | "paper" | "instrument" | "editorial";
  lang?: "zh" | "en" | "bilingual"; title_zh: string; title_en?: string; subtitle_zh?: string; subtitle_en?: string;
  byrne_palette?: Record<string, SemanticTone>; viewport: ViewportSpec; params: ParamSpec[]; nodes: GeomNodeBase[];
  marks?: MarkSpec[]; auxiliary_steps?: AuxiliaryStep[]; readouts?: ReadoutSpec[]; presets?: PresetSpec[];
  branches?: BranchSpec[]; witness_family?: WitnessSpec[]; break_premise?: BreakPremiseSpec[];
  sandbox_tools?: Array<"segment" | "perp" | "parallel" | "midpoint" | "measure">; challenge?: ChallengeSpec; display?: DisplayConfig;
}
export interface HostPayloadWrapper { scene: LucernGeomSceneV1; overrides?: Record<string, unknown>; kc_id?: string | null; lang?: string; }
export interface MountOptions { overrides?: Record<string, unknown>; kc_id?: string | null; lang?: string; }
export interface VT { w: number; h: number; p: number; x0: number; x1: number; y0: number; y1: number; sx: number; sy: number; ox: number; oy: number; u: boolean; }
export interface Point2D { x: number; y: number; }
export interface Circle2D { cx: number; cy: number; r: number; }
export interface SNV { k: 0 | 1 | 2 | 3 | 4; ok: boolean; p?: Point2D; c?: Circle2D; q?: Point2D[]; v?: number; }
export interface DagPlan { to: number[]; cy: boolean; }
export interface ExprCache { c: (raw: string | number) => [CompiledMathFn, string[]]; e: (raw: unknown, env: Readonly<Record<string, number>>) => number; }
export type CBM = Map<string, [Point2D, Point2D, 0 | 1]>;
export interface SolveCtx { sc: LucernGeomSceneV1; nd: readonly GeomNodeBase[]; pl: DagPlan; ec: ExprCache; ps: Record<string, number | string | boolean>; po: Map<string, Point2D>; bm: CBM; sl: Map<string, SNV>; ev: Record<string, number>; ex?: ExtraSolveFn; }
export type ExtraSolveFn = (node: GeomNodeBase, ctx: SolveCtx, depth: number) => Point2D | SNV | null;
export interface Geom2DHandle { destroy: () => void; setParams: (v: Record<string, unknown>) => void; getState: () => Record<string, number | string | boolean>; }

export interface GeomChromeHooks {
  onRst?: (nodeOv?: Record<string, Record<string, unknown>>, rstView?: boolean, full?: boolean) => void;
  onBtn?: (btn: HTMLElement) => boolean; onSync?: () => void; onDef?: (ids: string[]) => boolean;
  onLifecycle?: (active: boolean) => void; onCamera?: (cam: { yaw_deg?: number; pitch_deg?: number }) => void;
  onExp?: (svg: string, theme: "light" | "dark", maxBytes: number) => string;
  fb?: string;
}
// Tuple returned by internal mkChr for maximum minifier mangling across bundles:
// [0:stEl, 1:setSvg, 2:post, 3:postH, 4:flush, 5:dty, 6:stl, 7:sync, 8:note, 9:hid, 10:ro, 11:end, 12:ready, 13:rst, 14:fP, 15:destroy]
export type ChrT = [
  HTMLElement, (s: SVGSVGElement) => void, (m: Record<string, unknown>) => void, () => void, () => void,
  () => void, (v?: boolean) => boolean, () => void, (t: string | null, tn?: SemanticTone) => void,
  (nid: string, mid?: string) => boolean, () => void, () => void, () => void,
  (no?: Record<string, Record<string, unknown>>, v?: Record<string, unknown>, nt?: string | null, tn?: SemanticTone, rv?: boolean) => void,
  (n: string) => ParamSpec | undefined, () => void,
];
export interface GeomHostChromeOptions extends GeomChromeHooks {
  root: HTMLElement; scene: LucernGeomSceneV1; svg?: SVGSVGElement; engine: GeomEngineKind; lang?: string;
  kitId?: string; capabilities: string[]; paramValues: Record<string, number | string | boolean>;
  ec: ExprCache; ev: Record<string, number>; onRender: () => void; onSolve: () => void;
}
export interface Geom2DHooks {
  caps?: string[]; canDrag?: () => boolean;
  onInit?: (st: HTMLElement, vt: VT, ch: ChrT, svg: SVGSVGElement) => void;
  onBtn?: (btn: HTMLElement) => boolean; onRender?: (svg: SVGSVGElement, vt: VT, sl: ReadonlyMap<string, SNV>) => void;
  onExp?: (svg: string, theme: "light" | "dark", maxBytes: number) => string;
}

export { ab, at2, cs, hy, mn, mx, PI, sn, sq };
export const { acos: ac, round: rnd } = Math;
export const nf = Number.isFinite, isArr = Array.isArray, hasOwn = Object.hasOwn;
export const doc = typeof document !== "undefined" ? document : null, win = typeof window !== "undefined" ? window : null;
export const sa = (e: Element, k: string, v: string | number | boolean) => e.setAttribute(k, "" + v);
export const ga = (e: Element | null | undefined, k: string) => e?.getAttribute(k) ?? null;
export const qs = <T extends Element = HTMLElement>(s: string, r: ParentNode) => r.querySelector<T>(s);
export const qa = (s: string, cb: (el: HTMLElement) => void, r: ParentNode) => r.querySelectorAll<HTMLElement>(s).forEach(cb);
export const toneVar = (t?: string) => "var(--" + (t === "muted" ? "text-dim" : !t || t === "ink" ? "text" : t) + ")";
export const setRef = <T extends Element>(el: T, nd: { byrne_ref?: unknown }): T => { if (nd.byrne_ref) sa(el, "data-ref", String(nd.byrne_ref)); return el; };
const pt = (x: number, y: number): Point2D => ({ x, y });
const BB = toneVar("border-bright");
const addSeg = (sg: Segment2D[] | undefined, x1: number, y1: number, x2: number, y2: number) => sg?.push({ x1, y1, x2, y2 });
const mm = (q: string) => !!win?.matchMedia?.("(prefers-" + q + ")").matches;
export function isDarkTheme(): boolean {
  if (!doc) return false;
  const d = doc.documentElement.dataset;
  return d.theme === "dark" || d.dtThemeMode === "dark" ? true : d.theme === "light" || d.dtThemeMode === "light" ? false : mm("color-scheme: dark");
}

let svgNs: string | null = null;
export const tc = (e: Element, s: string) => (e.textContent = s);
export function createSvgEl<K extends keyof SVGElementTagNameMap>(tag: K, attrs?: Record<string, string | number>, p?: Element, dash?: boolean, txt?: string): SVGElementTagNameMap[K] {
  if (!svgNs && doc) { const d = doc.createElement("div"); d.innerHTML = "<svg></svg>"; svgNs = d.firstElementChild?.namespaceURI || ""; }
  const el = doc!.createElementNS(svgNs!, tag) as SVGElementTagNameMap[K];
  if (attrs) for (const k in attrs) if (k !== "fill-opacity" || +attrs[k] > 0) sa(el, k, attrs[k]);
  if (dash) sa(el, "stroke-dasharray", "5 4");
  if (txt !== undefined) tc(el, txt);
  p?.appendChild(el);
  return el;
}

export const f1 = (v: number) => v.toFixed(1);
export const P = (x: number, y: number) => f1(x) + " " + f1(y);
export const W = (vt: VT, sl: ReadonlyMap<string, SNV>, id: unknown) => { const p = getPt(sl, id); return p ? worldToPx(vt, p.x, p.y) : null; };
export const clampNum = (v: number, lo: number, hi: number) => (!nf(v) ? lo : v < lo ? lo : v > hi ? hi : v);

export const svgLn = (p: Element, x1: number, y1: number, x2: number, y2: number, stroke: string, sw = 1.5, dash?: boolean) =>
  createSvgEl("line", { x1: f1(x1), y1: f1(y1), x2: f1(x2), y2: f1(y2), stroke, "stroke-width": f1(sw) }, p, dash);
export const svgPath = (p: Element, d: string, stroke: string, sw = 1.8, fill = "none", fa = 0, dash?: boolean) =>
  createSvgEl("path", { d, stroke, "stroke-width": f1(sw), fill, "fill-opacity": fa }, p, dash);
export const svgCirc = (p: Element, cx: number, cy: number, r: number, fill: string, stroke: string, sw: number, fo = 0) =>
  createSvgEl("circle", { cx: f1(cx), cy: f1(cy), r: f1(r), fill, stroke, "stroke-width": f1(sw), "fill-opacity": fo }, p);

export function clampParamValue(spec: ParamSpec, raw: unknown): number | string | boolean {
  const k = spec.kind;
  if (k === "bool") { const s = String(raw); return s === "1" || s === "true" || (s !== "0" && s !== "false" && !!spec.initial); }
  if (k === "enum") { const s = String(raw ?? ""), opts = spec.options ?? []; return opts.some((o) => o.value === s) ? s : String(spec.initial ?? opts[0]?.value ?? ""); }
  const n = +(raw as number), v = clampNum(nf(n) ? n : +(spec.initial as number) || 0, spec.min ?? -Infinity, spec.max ?? Infinity);
  return k === "int" ? rnd(v) : v;
}
export function populateEnvFromParams(specs: readonly ParamSpec[], state: Readonly<Record<string, number | string | boolean>>, env: Record<string, number>): void {
  for (const p of specs) {
    const v = state[p.name] ?? p.initial;
    if (p.kind === "enum") {
      let idx = 0;
      (p.options ?? []).forEach((o, j) => { const m = o.value === String(v); if (m) idx = j; if (o.value && !/\W|^\d/.test(o.value)) env[p.name + "__" + o.value] = +m; });
      env[p.name + "__idx"] = idx;
    } else env[p.name] = p.kind === "bool" ? +!!v : nf(+v) ? +v : 0;
  }
}
export function resetParamState(specs: readonly ParamSpec[], ps: Record<string, number | string | boolean>, ov?: Record<string, unknown>): void {
  const uW = !ov || !Object.keys(ov).length;
  for (const p of specs) ps[p.name] = clampParamValue(p, ov && hasOwn(ov, p.name) ? ov[p.name] : uW && p.witness_init !== undefined ? p.witness_init : p.initial);
}
export function createExprCache(): ExprCache {
  const mp = new Map<string, [CompiledMathFn, string[]]>();
  const ec: ExprCache = {
    c: (raw) => { const k = String(raw ?? ""); let r = mp.get(k); if (!r) mp.set(k, r = compileScalarMathExprFast(k) ?? [() => NaN, []]); return r; },
    e: (raw, env) => ec.c(raw as string)[0](env),
  };
  return ec;
}
export function buildDagPlan(nds: readonly GeomNodeBase[], ec: ExprCache, is3d = false): DagPlan {
  const n = nds.length, ii = new Map<string, number>(), ind = Array<number>(n).fill(0), ch: number[][] = nds.map(() => []), to: number[] = [];
  nds.forEach((d, i) => ii.set(d.id, i));
  const add = (u: number | undefined, i: number) => { if (u !== undefined && u !== i && !ch[u].includes(i)) { ch[u].push(i); ind[i]++; } };
  nds.forEach((d, i) => {
    for (const k in d) if (!"|op|id|label|tone|preset|byrne_ref|".includes("|" + k + "|"))
      for (const x of isArr(d[k]) ? (d[k] as unknown[]) : [d[k]]) if (typeof x === "string") {
        const u = ii.get(x);
        if (u !== undefined) add(u, i);
        else for (const v of ec.c(x)[1]) if (!is3d || !d.z_expr || (v !== "x" && v !== "y")) add(ii.get(v.startsWith("pt_") && "_x,_y,_z".includes(v.slice(-2)) ? v.slice(3, -2) : v), i);
      }
  });
  for (let i = 0; i < n; i++) if (!ind[i]) to.push(i);
  for (let h = 0; h < to.length; h++) for (const v of ch[to[h]]) if (!--ind[v]) to.push(v);
  return { to, cy: to.length !== n };
}
export function drawPlacedLabels(
  svg: SVGSVGElement, gL: SVGGElement, lbls: LabelAnchorInput[], segs: Segment2D[], vw: number, vh: number,
  isDrag: boolean, dashL: boolean, prevP: Map<string, PlacedLabel>, wCache: Map<string, number>, mounted: boolean,
): boolean {
  const pl = placeLabels(lbls, segs, { minX: 8, minY: 8, maxX: vw - 8, maxY: vh - 8 }, { isDragging: isDrag, reducedMotion: mm("reduced-motion: reduce"), prevPlaced: prevP, widthCache: wCache });
  prevP.clear();
  pl.forEach((p, i) => { const ld = p.leader, lb = lbls[i]; if (lb.id) { if (ld) svgLn(gL, ld.x1, ld.y1, ld.x2, ld.y2, BB, 1, dashL); gL.appendChild(renderMathSvgLabel(lb.text, p.x, p.y, { cls: "lk-halo t", lblKey: lb.id + "|" + lb.text })); prevP.set(p.id, p); } });
  if (!mounted) cacheSvgTextWidths(svg, wCache);
  return true;
}

const PAL = "bg f7f5f0 161412 surface ffffff 201d1a text 1e1b18 efeae2 text-2 575049 b5ada3 text-dim 6e665d 9e968c border e3ddd1 36312c border-bright 8a8175 6e665c accent a84b18 e0834f accent-dim f3e7dc 3a261c on-accent ffffff 1a1410 info 2c6a9e 6cb0e8 ok 2a7b4f 5cc288 warn 9a5700 e6b252 risk b83c32 e87066 grid e8e2d6 2c2824".split(" ");
const bLen = (s: string) => new TextEncoder().encode(s).length;
function exportSvgSnapshot(svg: SVGSVGElement, th: "light" | "dark", before?: (s: string, th: "light" | "dark", m: number) => string): string {
  const dk = th === "dark", pal: Record<string, string> = {};
  for (let i = 0; i < PAL.length; i += 3) pal[PAL[i]] = "#" + PAL[i + (dk ? 2 : 1)];
  pal.ink = pal.text; pal.muted = pal["text-dim"];
  const vb = (ga(svg, "viewBox") || "0 0 640 400").split(/\s+/);
  let out = svg.outerHTML
    .replace(/<script[\s\S]*?<\/script>|<\/?[^>]*turbulence[^>]*>| (?:style|data-base-sw|tabindex)="[^"]*"/gi, "")
    .replace(/^<svg/i, '<svg color="' + pal.text + '" font-family="system-ui,-apple-system,sans-serif"')
    .replace(/class="lk-halo[^"]*"/g, (m) => m + ' paint-order="stroke" stroke="' + pal.surface + '" stroke-width="4" stroke-linejoin="round"');
  if (!/^<svg[^>]*>\s*(?:<g[^>]*>\s*)?<rect\b/i.test(out))
    out = out.replace(/^<svg[^>]*>/i, (m) => m + '<rect x="' + (vb[0] || 0) + '" y="' + (vb[1] || 0) + '" width="' + (vb[2] || 640) + '" height="' + (vb[3] || 400) + '" fill="' + pal.surface + '" rx="8"/>');
  if (before) out = before(out, th, 6e4);
  out = out.replace(/var\(\s*--([a-z0-9-]+)(?:\s*,[^)]+)?\)/gi, (_, k: string) => pal[k] ?? pal.text).split(String.fromCharCode(35 + svg.nodeType)).join("");
  for (const re of [/(\d+\.\d)\d+/g, /(\d+)\.\d+/g]) if (bLen(out) > 6e4) out = out.replace(re, (_, a: string) => a);
  return out;
}

export function mkChr(
  ctn: HTMLElement, scene: LucernGeomSceneV1, eng: GeomEngineKind, lang: string | undefined,
  caps: string[], ps: Record<string, number | string | boolean>, ec: ExprCache, ev: Record<string, number>,
  onR: () => void, onS: () => void,
  onRst?: GeomChromeHooks["onRst"], onBtn?: GeomChromeHooks["onBtn"], onSync?: GeomChromeHooks["onSync"],
  onDef?: GeomChromeHooks["onDef"], onLife?: GeomChromeHooks["onLifecycle"], onCam?: GeomChromeHooks["onCamera"],
  onExp?: GeomChromeHooks["onExp"], fbD = "\u2014", kitO?: string,
): ChrT {
  const { params, readouts, auxiliary_steps: auxSteps, challenge } = scene;
  const en = /^en/i.test(lang || scene.lang || ""), L = (zh: string, e?: string) => (en && e ? e : zh);
  const rootEl = doc?.documentElement, ds = rootEl?.dataset, cardEl = (doc && qs(".kit-card", doc)) || ctn;
  const gD = (e: Element | null | undefined, k: string) => ga(e, "data-" + k), ap = (el: Element, v: boolean) => sa(el, "aria-pressed", v);
  const nonce = (ga(doc && qs('meta[name="lucern-kit-nonce"],meta[name="lucern-nonce"]', doc), "content") || "").trim();
  const kitId = kitO || (gD(rootEl, "kit-id") || gD(doc?.body, "kit-id") || "").trim();
  let off = false, exp = false, raf = 0, drty = false, stlV = true, sTmr: ReturnType<typeof setTimeout> | undefined;
  let roObj: ResizeObserver | null = null, io: IntersectionObserver | null = null, svgEl: SVGSVGElement | null = null;
  let revAux = auxSteps?.length ?? 0, activeRefs: string[] | null = null, lastHover: string | null = null;

  const post = (m: Record<string, unknown>) => { if (win && win.parent !== win) win.parent.postMessage({ nonce, ...m }, "*"); };
  const postH = () => {
    if (!doc) return;
    const h = clampNum(rnd((cardEl.getBoundingClientRect().height || rootEl!.scrollHeight) + 24.499), 260, 2400);
    post({ type: "lucern-kit-height", id: kitId, height: h });
    post({ v: 2, type: "lk:height", kit_id: kitId, height: h });
  };
  const flush = () => { if (!raf && drty && !off && !exp) raf = win?.requestAnimationFrame(() => { raf = 0; drty = false; onR(); }) ?? 0; };
  let stEl = qs("[data-lk-stage]", ctn);
  if (stEl) tc(stEl, ""); else stEl = ctn.appendChild(doc!.createElement("div"));
  stEl.style.cssText = "position:relative;overflow:hidden";
  const ntEl = qs("[data-lk-note]", ctn);
  const note = (text: string | null, tone?: SemanticTone) => { if (!ntEl) return; ntEl.hidden = !text; if (text) { ntEl.style.borderLeftColor = toneVar(tone); tc(ntEl, replaceMathSymbols(text)); } };
  const unk = new Set(params.filter((p) => p.role === "unknown_target").map((p) => p.name));
  const rMap = new Map<string, HTMLElement>();
  qa("[data-readout-id]", (p) => { const id = gD(p, "readout-id"); if (id) rMap.set(id, qs("b", p) || p); }, ctn);
  const fP = (n: string) => params.find((p) => p.name === n);
  const setVals = (v: Record<string, unknown>) => { for (const k in v) { const sp = fP(k); if (sp) ps[k] = clampParamValue(sp, v[k]); } };
  const sync = () => {
    qa("[data-param]", (el) => {
      const p = fP(gD(el, "param") || ""); if (!p) return;
      const v = ps[p.name], k = p.kind;
      if (k === "enum") qa("button", (b) => ap(b, gD(b, "val") === String(v)), el);
      else if (k === "bool") ap(el, !!v);
      else if (el.tagName === "INPUT") {
        const inp = el as HTMLInputElement, st = inp.previousElementSibling, lo = +inp.min || 0, hi = inp.max === "" ? 100 : +inp.max;
        inp.value = String(v); if (st) tc(st, v + (p.unit ?? ""));
        inp.style.setProperty("--pct", f1(clampNum(hi > lo ? ((+v - lo) / (hi - lo)) * 100 : 50, 0, 100)) + "%");
      }
    }, ctn);
    onSync?.();
  };
  const onParam = (name: string, val: number | string | boolean, delay = false) => {
    stlV = false; clearTimeout(sTmr);
    if (delay) sTmr = setTimeout(() => { stlV = true; onR(); }, 120);
    ps[name] = val; onS(); sync(); onR();
  };
  const rst = (nodeOv?: Record<string, Record<string, unknown>>, vals?: Record<string, unknown>, nt?: string | null, tn?: SemanticTone, rstView = false) => {
    if (!vals) resetParamState(params, ps); else setVals(vals);
    onRst?.(nodeOv, rstView, !vals);
    stlV = true; sync(); if (nt !== undefined) note(nt, tn);
    onS(); onR();
  };
  const auxCEl = qs('[data-aux="count"]', ctn), auxREl = qs('[data-aux="reason"]', ctn);
  const renderAux = () => {
    if (!auxSteps || !auxREl || !auxCEl) return;
    tc(auxCEl, revAux + "/" + auxSteps.length);
    const st = auxSteps.find((s) => s.step_index === revAux) || auxSteps[revAux - 1];
    tc(auxREl, !revAux ? L("\u539f\u59cb\u56fe\u5f62", "Base") : st ? replaceMathSymbols(L(st.reason_zh, st.reason_en)) : "");
  };
  renderAux();

  const emitH = (ref: string | null) => { if (ref !== lastHover) { lastHover = ref; post({ v: 2, type: "lk:hover", refs: ref ? [ref] : null }); } };
  const setRefs = (v: unknown) => { activeRefs = isArr(v) && v.length ? v.map(String) : null; };
  const isTh = (v: unknown): v is "light" | "dark" => v === "light" || v === "dark";
  const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object";
  const applyHighlight = (bind = false) => qa("[data-ref]", (el) => {
    const ref = gD(el, "ref") || "", lit = !!(activeRefs && activeRefs.includes(ref)), dim = !!(activeRefs && !lit);
    if (bind) {
      if (!el.hasAttribute("tabindex")) sa(el, "tabindex", 0);
      el.onpointerenter = el.onfocus = () => emitH(ref);
      el.onpointerleave = el.onblur = () => emitH(null);
    }
    if (svgEl?.contains(el)) {
      let bSw = gD(el, "base-sw");
      if (bSw === null) sa(el, "data-base-sw", bSw = ga(el, "stroke-width") || "");
      if (lit || bSw) sa(el, "stroke-width", lit ? (+bSw > 0 ? +bSw * 1.45 : 2.9).toFixed(2) : bSw);
      else el.removeAttribute("stroke-width");
      if (dim) sa(el, "opacity", 0.38); else el.removeAttribute("opacity");
    } else {
      el.classList.toggle("is-lit", lit);
      el.style.opacity = dim ? "0.38" : "";
    }
  }, ctn);

  ctn.oninput = (e) => { const i = e.target as HTMLInputElement | null, p = fP(gD(i, "param") || ""); if (p) onParam(p.name, p.kind === "int" ? rnd(+i!.value) : +i!.value, true); };
  ctn.onclick = (e) => {
    const t = (e.target as HTMLElement | null)?.closest?.("button") as HTMLElement | null;
    if (!t || onBtn?.(t)) return;
    const val = gD(t, "val"), par = gD(t, "param"), aux = gD(t, "aux"), chK = gD(t, "ch"), pr = t.parentElement;
    if (val !== null && pr) {
      const pN = gD(pr, "param"), gK = gD(pr, "pill-group") as "branches" | "presets" | "witness_family" | "break_premise" | null;
      if (pN) onParam(pN, val);
      else if (gK) {
        const it = scene[gK]?.find((x) => x.id === val);
        qa("button", (x) => ap(x, x === t), pr);
        if (it) rst((it as WitnessSpec).node_overrides, it.values ?? {}, (it as BreakPremiseSpec).counterexample_zh ?? (it as PresetSpec).note_zh ?? (it as BranchSpec).condition_zh ?? null, gK[0] === "p" ? "accent" : gK[2] === "e" ? "risk" : "info");
      }
    } else if (par) onParam(par, !ps[par]);
    else if (gD(t, "go") === "reset") rst(undefined, undefined, null, undefined, true);
    else if (aux && auxSteps?.length) { revAux = clampNum(revAux + (aux === "next" ? 1 : -1), 0, auxSteps.length); renderAux(); onR(); }
    else if (chK && challenge) {
      const chSt = qs('[data-ch="status"]', ctn), isH = chK === "hint";
      let ok = false;
      if (!isH) {
        const l = ec.e(challenge.lhs_expr, ev), r = ec.e(challenge.rhs_expr, ev), tol = challenge.tol ?? 1e-3, d = l - r;
        ok = !!(nf(l + r) && { lt: d < 0, le: d <= 0, gt: d > 0, ge: d >= 0, eq: ab(d) <= tol, ne: ab(d) > tol }[challenge.op]);
        post({ v: 2, type: "lk:challenge", scene_id: scene.scene_id, passed: ok, mutates_mastery: false });
      }
      if (chSt) { chSt.style.color = toneVar(isH ? "info" : ok ? "ok" : "warn"); tc(chSt, isH || ok ? replaceMathSymbols(isH ? challenge.hint_zh : challenge.success_zh) : L("\u5c1a\u672a\u8fbe\u6210", "Not yet")); }
    }
  };
  sync();

  const onMsg = (e: MessageEvent) => {
    const d = e.data as Record<string, unknown> | null, t = d?.type;
    if (!isObj(d) || typeof t !== "string") return;
    const srcOk = e.source === win!.parent;
    if ((d.v === 2 || t[2] === ":") ? (d.v !== 2 || !nonce || d.nonce !== nonce || !srcOk) : ((e.source && !srcOk) || (nonce && !t.endsWith("theme") && d.nonce !== nonce))) return;
    try { if (bLen(JSON.stringify(d)) > 65536) return; } catch { return; }
    if (t.endsWith("theme") && isTh(d.theme)) { if (ds) ds.theme = d.theme; onR(); }
    else if (t.endsWith("pause") || t.endsWith("lifecycle")) { exp = t[2] === ":" ? d.active === false : !!d.paused; onLife?.(!exp); flush(); }
    else if (t.endsWith("params")) { const v = d.values ?? d.params; if (isObj(v)) rst(undefined, v); }
    else if (t === "lk:highlight") { setRefs(d.refs); applyHighlight(); }
    else if (t === "lk:keyframe" && typeof d.frame_index === "number") {
      if (isObj(d.values)) setVals(d.values);
      if (typeof d.reveal_aux_up_to === "number" && auxSteps?.length) { revAux = clampNum(rnd(d.reveal_aux_up_to), 0, auxSteps.length); renderAux(); }
      if (isObj(d.camera)) onCam?.(d.camera as { yaw_deg?: number; pitch_deg?: number });
      if (d.highlight_refs !== undefined) setRefs(d.highlight_refs);
      sync(); onS(); onR();
    } else if (t === "lk:export-svg" && svgEl) {
      const cur = isDarkTheme() ? "dark" : "light", th = isTh(d.resolved_theme) ? d.resolved_theme : cur, prevTh = ds?.theme, swTh = ds && th !== cur;
      if (swTh) { ds!.theme = th; onR(); }
      post({ v: 2, type: "lk:svg-snapshot", request_id: String(d.request_id || ""), svg: exportSvgSnapshot(svgEl, th, onExp) });
      if (swTh) { if (prevTh) ds!.theme = prevTh; else delete ds!.theme; onR(); }
    }
  };
  if (win) {
    win.addEventListener("message", onMsg);
    if (win.ResizeObserver) (roObj = new win.ResizeObserver(postH)).observe(cardEl);
    if (win.IntersectionObserver) (io = new win.IntersectionObserver((es) => { for (const x of es) off = !x.isIntersecting; onLife?.(!off && !exp); flush(); })).observe(ctn);
  }
  const destroy = () => { clearTimeout(sTmr); win?.removeEventListener("message", onMsg); win?.cancelAnimationFrame?.(raf); roObj?.disconnect(); io?.disconnect(); };

  return [
    stEl, (s) => { svgEl = s; }, post, postH, flush, () => { drty = true; }, (v) => (v !== undefined ? (stlV = v) : stlV),
    sync, note, (nid, mid) => !!auxSteps?.some((st) => st.step_index > revAux && (mid ? st.mark_ids?.includes(mid) : st.node_ids.includes(nid))),
    () => {
      for (const rd of readouts ?? []) {
        const el = rMap.get(rd.id); if (!el) continue;
        const [fn, fvs] = ec.c(rd.expr), fb = rd.fallback_zh ?? fbD;
        let val: number;
        tc(el, rd.mask_unknown || fvs.some((fv) => unk.has(fv)) ? "?" : rd.skip_if_undefined && onDef && !onDef(rd.skip_if_undefined) ? fb : nf(val = fn(ev)) ? (ab(val) < 1e-11 ? 0 : val).toFixed(rd.precision ?? 2) + (rd.unit ?? "") : fb);
      }
    },
    () => { applyHighlight(true); postH(); },
    () => { post({ v: 2, type: "lk:ready", kit_id: kitId, engine: eng, capabilities: caps }); if (ds && !ds.theme && isDarkTheme()) ds.theme = "dark"; },
    rst, fP, destroy,
  ];
}

export function createGeomHostChrome(o: GeomHostChromeOptions) {
  const c = mkChr(o.root, o.scene, o.engine, o.lang, o.capabilities, o.paramValues, o.ec, o.ev, o.onRender, o.onSolve, o.onRst, o.onBtn, o.onSync, o.onDef, o.onLifecycle, o.onCamera, o.onExp, o.fb, o.kitId);
  if (o.svg) c[1](o.svg);
  return c;
}

export function worldToPx(vt: VT, wx: number, wy: number): [number, number] { return [vt.ox + wx * vt.sx, vt.oy - wy * vt.sy]; }
export function pxToWorld(vt: VT, px: number, py: number): [number, number] { return [(px - vt.ox) / vt.sx, (vt.oy - py) / vt.sy]; }

export function clipSegmentToRect(x1: number, y1: number, x2: number, y2: number, x0: number, y0: number, x1b: number, y1b: number): [number, number, number, number] | null {
  if (!nf(x1 + y1 + x2 + y2)) return null;
  let t0 = 0, t1 = 1; const dx = x2 - x1, dy = y2 - y1;
  const cl = (p: number, q: number) => { if (!p) return q >= 0; const r = q / p; if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; } else { if (r < t0) return false; if (r < t1) t1 = r; } return true; };
  return cl(-dx, x1 - x0) && cl(dx, x1b - x1) && cl(-dy, y1 - y0) && cl(dy, y1b - y1) ? [x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy] : null;
}

export function autoBootGeom(eng: GeomEngineKind, mount: (el: HTMLElement, s: LucernGeomSceneV1, o?: MountOptions) => Geom2DHandle): void {
  if (!doc) return;
  const run = () => {
    try {
      const q = <T extends Element = HTMLElement>(s: string) => doc.querySelector<T>(s);
      const p = JSON.parse(q("#lucern-geom-scene")?.textContent || "") as Record<string, unknown>;
      const w = (p.scene ? p : { scene: p }) as unknown as HostPayloadWrapper;
      const rt = q("#lucern-geom-root") || q("[data-lucern-geom-root],.kit-card");
      if (w.scene?.engine === eng && rt) mount(rt, w.scene, w);
    } catch { /* ignore */ }
  };
  if (doc.readyState[0] === "l") doc.addEventListener("DOMContentLoaded", run, { once: true });
  else run();
}

export const createBM = (): CBM => new Map();
export const getPt = (s: ReadonlyMap<string, SNV>, id: unknown) => { const v = s.get(id as string); return v?.ok && v.p && nf(v.p.x + v.p.y) ? v.p : null; };
export const getCirc = (s: ReadonlyMap<string, SNV>, id: unknown) => { const v = s.get(id as string); return v?.ok && v.c && nf(v.c.r) && v.c.r >= 0 ? v.c : null; };
export const lp = (a: Point2D, b: Point2D, t: number) => pt(a.x + t * (b.x - a.x), a.y + t * (b.y - a.y));
export const footPt = (p: Point2D, a: Point2D, b: Point2D): Point2D | null => { const dx = b.x - a.x, dy = b.y - a.y, l2 = dx * dx + dy * dy; return l2 < 1e-24 ? null : lp(a, b, ((p.x - a.x) * dx + (p.y - a.y) * dy) / l2); };
export const pair2x2 = (id: string, p0: Point2D, p1: Point2D, initIdx: 0 | 1, cont: boolean, mem: CBM): Point2D => {
  if (!cont) return initIdx ? p1 : p0;
  const prev = mem.get(id), idx = prev ? prev[2] : initIdx;
  const d2 = (a: Point2D, b: Point2D) => (a.x - b.x) ** 2 + (a.y - b.y) ** 2;
  const ord: [Point2D, Point2D, 0 | 1] = prev && d2(p0, prev[1]) + d2(p1, prev[0]) < d2(p0, prev[0]) + d2(p1, prev[1]) ? [p1, p0, idx] : [p0, p1, idx];
  mem.set(id, ord); return ord[idx];
};
export const radPts = (c: Circle2D, dx: number, dy: number, d: number, aw: number): [Point2D, Point2D] => {
  const h = sq(mx(0, c.r * c.r - aw * aw)), ux = dx / d, uy = dy / d;
  return [pt(c.cx + aw * ux - h * uy, c.cy + aw * uy + h * ux), pt(c.cx + aw * ux + h * uy, c.cy + aw * uy - h * ux)];
};

export function solveSingleNode(node: GeomNodeBase, ctx: SolveCtx, depth = 0): SNV {
  const { sl, ev, ec, po } = ctx, op = node.op;
  const P = (id: unknown) => getPt(sl, id), E = (raw: unknown) => ec.e(raw as string, ev);
  const a = P(node.a), b = P(node.b), br = node.init_branch ?? node.branch_lock, cont = node.branch_lock === "continuous";
  if (op === "circle") {
    const ctr = P(node.center), tp = P(node.through);
    const r = !ctr ? NaN : node.through ? (tp ? hy(tp.x - ctr.x, tp.y - ctr.y) : NaN) : E(node.radius_expr);
    return ctr && nf(r) && r >= 0 ? { k: 1, ok: true, c: { cx: ctr.x, cy: ctr.y, r } } : { k: 1, ok: false };
  }
  if (op.startsWith("measure_")) {
    let v = NaN; const m = op[8], m2 = op[9];
    if (m === "d" && m2 === "i" && a && b) v = hy(b.x - a.x, b.y - a.y);
    else if (m === "d") { const o = P(node.o); if (o && a && b) v = (a.x - o.x) * (b.x - o.x) + (a.y - o.y) * (b.y - o.y); }
    else {
      const isA = op[14] === "d", c = P(node.c), p1 = isA ? P(node.vertex) : a, p2 = isA ? a : b, p3 = isA ? p1 : c, p4 = isA ? c : P(node.d);
      if (p1 && p2 && p3 && p4) { const ux = p2.x - p1.x, uy = p2.y - p1.y, vx = p4.x - p3.x, vy = p4.y - p3.y, d = hy(ux, uy) * hy(vx, vy); if (d > 1e-12) { const csV = (ux * vx + uy * vy) / d; v = (ac(clampNum(isA ? csV : ab(csV), -1, 1)) * 180) / PI; } }
    }
    ev[node.id] = v; return { k: 3, ok: nf(v), v };
  }
  let p: Point2D | null = null;
  if (op === "point_free") p = po.get(node.id) ?? pt(+node.x!, +node.y!);
  else if (op === "point_expr") p = pt(E(node.x), E(node.y));
  else if (op === "midpoint") p = a && b ? lp(a, b, 0.5) : null;
  else if (op === "foot_perp") { const q = P(node.p); p = q && a && b ? footPt(q, a, b) : null; }
  else if (op === "intersect_ll") {
    const c = P(node.c), d = P(node.d);
    if (a && b && c && d) {
      const dx1 = b.x - a.x, dy1 = b.y - a.y, dx2 = d.x - c.x, dy2 = d.y - c.y, det = dx1 * dy2 - dy1 * dx2;
      if (ab(det) >= 1e-12) p = lp(a, b, ((c.x - a.x) * dy2 - (c.y - a.y) * dx2) / det);
    }
  } else if (op === "intersect_cl") {
    const cr = getCirc(sl, node.circle);
    if (cr && a && b) {
      const dx = b.x - a.x, dy = b.y - a.y, qa = dx * dx + dy * dy, fx = a.x - cr.cx, fy = a.y - cr.cy, hb = fx * dx + fy * dy, disc = hb * hb - qa * (fx * fx + fy * fy - cr.r * cr.r);
      if (qa >= 1e-24 && disc >= 0) {
        const s = sq(mx(0, disc)), d = hb > 0 ? s : -s, L0 = (t: number) => lp(a, b, (-hb + t) / qa);
        p = pair2x2(node.id, L0(d), L0(-d), +(br === "far" || br === 1) as 0 | 1, cont, ctx.bm);
      }
    }
  } else if (op === "intersect_cc") {
    const c1 = getCirc(sl, node.c1), c2 = getCirc(sl, node.c2);
    if (c1 && c2) {
      const dx = c2.cx - c1.cx, dy = c2.cy - c1.cy, d = hy(dx, dy);
      if (d >= 1e-12 && d <= c1.r + c2.r + 1e-12 && d >= ab(c1.r - c2.r) - 1e-12) {
        const [p0, p1] = radPts(c1, dx, dy, d, (c1.r * c1.r - c2.r * c2.r + d * d) / (2 * d));
        p = pair2x2(node.id, p0, p1, +(br === 1) as 0 | 1, cont, ctx.bm);
      }
    }
  } else if (op === "transform_pt") {
    const src = P(node.src), k = node.kind, ctr = node.center ? P(node.center) : pt(0, 0);
    if (src) {
      if (k === "translate") p = pt(src.x + E(node.dx_expr ?? 0), src.y + E(node.dy_expr ?? 0));
      else if (k === "reflect_line") { const ft = a && b && footPt(src, a, b); if (ft) p = lp(src, ft, 2); }
      else if (ctr) {
        if (k === "reflect_point" || k === "homothety") p = lp(ctr, src, (k as string)[0] === "r" ? -1 : E(node.scale_expr ?? 1));
        else if (k === "rotate") { const rad = (E(node.deg_expr ?? +(node.deg ?? 0)) * PI) / 180, cv = cs(rad), sv = sn(rad), vx = src.x - ctr.x, vy = src.y - ctr.y; p = pt(ctr.x + vx * cv - vy * sv, ctr.y + vx * sv + vy * cv); }
      }
    }
  } else if (ctx.ex) {
    const res = ctx.ex(node, ctx, depth);
    if (res && "k" in res) return res;
    p = res;
  } else return { k: 2, ok: true };

  const ok = !!(p && nf(p.x + p.y));
  ev["pt_" + node.id + "_x"] = ok ? p!.x : NaN; ev["pt_" + node.id + "_y"] = ok ? p!.y : NaN;
  return ok ? { k: 0, ok: true, p: p! } : { k: 0, ok: false };
}

export function renderGridAndAxes(svg: SVGSVGElement, vt: VT, grid: boolean, axes: boolean, ticks: boolean, niceFn?: (s: number) => number, lbls?: LabelAnchorInput[], segs?: Segment2D[]): void {
  const gG = grid ? createSvgEl("g", { opacity: 0.45 }, svg) : null, gAx = axes ? createSvgEl("g", undefined, svg) : null;
  const p = vt.p, rw = vt.w - p, rh = vt.h - p, ay = clampNum(vt.oy, p, rh), ax = clampNum(vt.ox, p, rw);
  if (gAx) { const ln = (x1: number, y1: number, x2: number, y2: number) => { svgLn(gAx, x1, y1, x2, y2, BB, 1.3); addSeg(segs, x1, y1, x2, y2); }; ln(p, ay, rw, ay); ln(ax, p, ax, rh); }
  for (let isY = 0; isY < 2; isY++) {
    const lo = isY ? vt.y0 : vt.x0, hi = isY ? vt.y1 : vt.x1, step = niceFn ? niceFn(hi - lo) : 1;
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
      const q = isY ? vt.oy - v * vt.sy : vt.ox + v * vt.sx;
      if (gG && q >= p && q <= (isY ? rh : rw)) svgLn(gG, isY ? p : q, isY ? q : p, isY ? rw : q, isY ? q : rh, toneVar("border"), 1);
      if (gAx && ticks && ab(v) >= 1e-9) {
        const tx = isY ? mx(p - 4, ax - 5) : q, ty = isY ? q + 3.5 : mn(vt.h - 8, ay + 13), txt = "" + +v.toFixed(2), tl = txt.length;
        createSvgEl("text", { x: f1(tx), y: f1(ty), "text-anchor": isY ? "end" : "middle", "font-size": 12, fill: toneVar("muted") }, gAx, false, txt);
        lbls?.push({ id: "", text: "", ax: isY ? tx - tl * 3.5 : tx, ay: ty - 3, width: tl * 7.5 + 4, height: 15, fixed: 1 });
      }
    }
  }
}

export function renderBasicShapeNode(g: SVGGElement, nd: GeomNodeBase, vt: VT, sl: ReadonlyMap<string, SNV>, segs: Segment2D[], col: string, sw: number): boolean {
  const op = nd.op, dash = !!nd.dashed;
  if (op === "segment" || op === "ray" || op === "line") {
    const a = getPt(sl, nd.a), b = getPt(sl, nd.b); if (!a || !b) return true;
    let x1 = a.x, y1 = a.y, x2 = b.x, y2 = b.y;
    if (op !== "segment") {
      const dx = b.x - a.x, dy = b.y - a.y, l = hy(dx, dy); if (l < 1e-12) return true;
      const k = (hy(vt.x1 - vt.x0, vt.y1 - vt.y0) * 2) / l, ux = dx * k, uy = dy * k;
      if (op === "line") { x1 = a.x - ux; y1 = a.y - uy; }
      x2 = a.x + ux; y2 = a.y + uy;
    }
    const cl = clipSegmentToRect(x1, y1, x2, y2, vt.x0, vt.y0, vt.x1, vt.y1);
    if (cl) { const [p1, q1] = worldToPx(vt, cl[0], cl[1]), [p2, q2] = worldToPx(vt, cl[2], cl[3]); addSeg(segs, p1, q1, p2, q2); setRef(svgLn(g, p1, q1, p2, q2, col, sw, dash), nd); }
    return true;
  }
  if (op === "circle") {
    const sv = sl.get(nd.id);
    if (sv?.ok && sv.c) {
      const [cx, cy] = worldToPx(vt, sv.c.cx, sv.c.cy);
      const fa = nd.fill_alpha ?? 0;
      setRef(createSvgEl("ellipse", { cx: f1(cx), cy: f1(cy), rx: f1(sv.c.r * vt.sx), ry: f1(sv.c.r * vt.sy), fill: fa > 0 ? col : "none", stroke: col, "stroke-width": f1(sw), "fill-opacity": fa }, g, dash), nd);
    }
    return true;
  }
  if (op === "polygon" && isArr(nd.pts)) {
    const pts = nd.pts.map((id) => W(vt, sl, id)).filter(Boolean) as [number, number][];
    if (pts.length === nd.pts.length && pts.length >= 3) {
      let d = "";
      pts.forEach((p, k) => { const q = pts[(k + 1) % pts.length]; addSeg(segs, p[0], p[1], q[0], q[1]); d += (k ? "L" : "M") + P(p[0], p[1]); });
      const fa = nd.fill_alpha ?? 0.14;
      setRef(svgPath(g, d + "Z", col, sw, fa > 0 ? col : "none", fa, dash), nd);
    }
    return true;
  }
  return false;
}

export function renderMarksSvg(gM: SVGGElement, sc: LucernGeomSceneV1, vt: VT, sl: ReadonlyMap<string, SNV>, env: Readonly<Record<string, number>>, ec: ExprCache, lbls: LabelAnchorInput[], hid: (nid: string, mid?: string) => boolean): void {
  for (const mk of sc.marks ?? []) {
    if (hid("", mk.id)) continue;
    const a = W(vt, sl, mk.a); if (!a) continue;
    const mC = toneVar(mk.tone ?? "muted");
    if (mk.kind[0] === "r" || mk.kind[0] === "a") {
      const v = W(vt, sl, mk.vertex), c = W(vt, sl, mk.c); if (!v || !c) continue;
      const vx = v[0], vy = v[1], dx1 = a[0] - vx, dy1 = a[1] - vy, dx2 = c[0] - vx, dy2 = c[1] - vy;
      if (mk.kind[0] === "r") {
        const ul = hy(dx1, dy1), wl = hy(dx2, dy2); if (ul < 1e-6 || wl < 1e-6) continue;
        const s = mk.size_px ?? 10, u = s / ul, w = s / wl, ux = dx1 * u, uy = dy1 * u, wx = dx2 * w, wy = dy2 * w;
        setRef(svgPath(gM, "M" + P(vx + ux, vy + uy) + "L" + P(vx + ux + wx, vy + uy + wy) + "L" + P(vx + wx, vy + wy), mC, 1.4), mk);
      } else {
        const a1 = at2(dy1, dx1), a2 = at2(dy2, dx2), df = ((a2 - a1 + 3 * PI) % (PI * 2)) - PI;
        for (let k = 0; k < (mk.arcs ?? 1); k++) { const r = 15 + k * 3.5; setRef(svgPath(gM, "M" + P(vx + r * cs(a1), vy + r * sn(a1)) + "A" + P(r, r) + " 0 0 " + +(df >= 0) + " " + P(vx + r * cs(a2), vy + r * sn(a2)), mC, 1.3), mk); }
      }
    } else if (mk.kind[0] === "m") {
      const b = W(vt, sl, mk.b); if (!b) continue;
      const dx = b[0] - a[0], dy = b[1] - a[1], len = hy(dx, dy), val = ec.e(mk.value_expr ?? "0", env); let txt = mk.prefix ?? "";
      if (sc.display?.label_mode !== "symbolic" && nf(val)) txt += val.toFixed(mk.precision ?? 1) + (mk.unit ?? "");
      else if (txt.endsWith("=")) txt = txt.slice(0, -1);
      if (txt) lbls.push({ id: "mk_" + mk.id, text: txt, ax: 0.5 * (a[0] + b[0]), ay: 0.5 * (a[1] + b[1]), nx: len > 1e-6 ? -dy : 0, ny: len > 1e-6 ? dx : -1 });
    }
  }
}

export function mountGeom2D(
  container: HTMLElement, scene: LucernGeomSceneV1, opts: MountOptions | undefined,
  eng: GeomEngineKind, u: boolean,
  dr: (sv: SVGSVGElement, sg: Segment2D[], lb: LabelAnchorInput[], gp: SVGGElement, cx: SolveCtx, vt: VT, nd: readonly GeomNodeBase[], hd: (nid: string, mid?: string) => boolean, st: boolean) => void,
  ex?: ExtraSolveFn,
  dx?: (nd: GeomNodeBase, wx: number, wy: number, vt: VT, sl: ReadonlyMap<string, SNV>, fP: (n: string) => ParamSpec | undefined, updP: (n: string, v: number | string | boolean) => void) => void,
  init?: (st: HTMLElement, vt: VT) => void,
  hooks?: Geom2DHooks,
): Geom2DHandle {
  const { params, nodes, viewport: vp } = scene;
  const ec = createExprCache();
  let wNodes = nodes, plan = buildDagPlan(wNodes, ec), hasNodeOv = false;
  const ps: Record<string, number | string | boolean> = {};
  resetParamState(params, ps, opts?.overrides);

  const po = new Map<string, Point2D>(), bm: CBM = new Map(), sl = new Map<string, SNV>(), ev: Record<string, number> = {};
  const vw = clampNum(rnd(vp.width || 640), 320, 1200), vh = clampNum(rnd(vp.height || 400), 220, 900), pad = clampNum(vp.padding_px ?? 28, 16, 96), b = vp.bounds;
  const bn = (i: number) => (b && nf(b[i]) ? b[i] : null), x0 = bn(0) ?? -5, x1 = (bn(1) ?? -1e9) > x0 ? b![1] : x0 + 10, y0 = bn(2) ?? -5, y1 = (bn(3) ?? -1e9) > y0 ? b![3] : y0 + 10;
  const sxV = (vw - 2 * pad) / (x1 - x0), syV = (vh - 2 * pad) / (y1 - y0), sx = u ? mn(sxV, syV) : sxV, sy = u ? sx : syV, cx0 = vw * 0.5, cy0 = vh * 0.5;
  const vt: VT = { w: vw, h: vh, p: pad, x0, x1, y0, y1, sx, sy, u, ox: cx0 - 0.5 * (x0 + x1) * sx, oy: cy0 + 0.5 * (y0 + y1) * sy };
  const axA = clampNum(vt.ox, pad, vw - pad), ayA = clampNum(vt.oy, pad, vh - pad);
  const ctx: SolveCtx = { sc: scene, nd: wNodes, pl: plan, ec, ps, po, bm, sl, ev, ex };

  const solve = () => {
    populateEnvFromParams(params, ps, ev);
    for (const idx of plan.to) sl.set(wNodes[idx].id, solveSingleNode(wNodes[idx], ctx, 0));
  };

  let render = () => {};
  const ch = mkChr(
    container, scene, eng, opts?.lang, hooks?.caps ?? ["2d", "byrne", "export-svg"], ps, ec, ev, () => render(), solve,
    (nodeOv, _rv, full) => {
      if (full) { po.clear(); bm.clear(); }
      if (nodeOv || hasNodeOv) {
        hasNodeOv = !!nodeOv;
        wNodes = nodeOv ? nodes.map((n) => (hasOwn(nodeOv, n.id) ? { ...n, ...nodeOv[n.id] } : n)) : nodes;
        ctx.nd = wNodes; ctx.pl = plan = buildDagPlan(wNodes, ec);
      }
      sl.clear();
    },
    hooks?.onBtn, undefined, (ids) => ids.every((id) => sl.get(id)?.ok), undefined, undefined, hooks?.onExp,
  );

  if (plan.cy) ch[8]("Cyclic dependency", "risk");
  else {
    init?.(ch[0], vt);
    const svg = createSvgEl("svg", { class: "ve-svg", viewBox: "0 0 " + vt.w + " " + vt.h, role: "img", "aria-label": scene.title_zh, style: "position:relative;touch-action:none;user-select:none" }, ch[0]);
    ch[1](svg);
    hooks?.onInit?.(ch[0], vt, ch, svg);
    let drag = false, dragId: string | null = null, mounted = false;
    const prevP = new Map<string, PlacedLabel>(), wCache = new Map<string, number>();
    svg.onpointermove = (e) => {
      if (!drag || !dragId) return;
      const nd = wNodes.find((n) => n.id === dragId), r = svg.getBoundingClientRect(); if (!nd || r.width <= 0 || r.height <= 0) return;
      const [wx, wy] = pxToWorld(vt, ((e.clientX - r.left) / r.width) * vt.w, ((e.clientY - r.top) / r.height) * vt.h);
      if (nd.op === "point_free") {
        const snp = (v: number, s: number, lo: number, hi: number) => clampNum(nd.snap_grid && ab(v - rnd(v)) * s < 6 ? rnd(v) : v, lo, hi);
        po.set(nd.id, pt(snp(wx, vt.sx, vt.x0, vt.x1), snp(wy, vt.sy, vt.y0, vt.y1)));
        solve();
      } else if (dx) { dx(nd, wx, wy, vt, sl, ch[14], (n, v) => { ps[n] = v; solve(); }); ch[7](); }
      ch[5](); ch[4]();
    };
    svg.onpointerup = svg.onpointercancel = () => { if (drag) { drag = false; dragId = null; ch[6](true); render(); } };

    render = () => {
      tc(svg, "");
      const segs: Segment2D[] = [], lbls: LabelAnchorInput[] = [], gP = createSvgEl("g"), gL = createSvgEl("g");
      dr(svg, segs, lbls, gP, ctx, vt, wNodes, ch[9], ch[6]());
      for (const nd of wNodes) {
        if (nd.hidden || ch[9](nd.id)) continue;
        const p = getPt(sl, nd.id); if (!p) continue;
        const [px, py] = worldToPx(vt, p.x, p.y), dg = !!nd.draggable, col = toneVar(nd.tone ?? (dg ? "accent" : "ink"));
        const mkP = (r: number, fill: string, st: string, sw: number, fo = 0) => svgCirc(gP, px, py, r, fill, st, sw, fo);
        if (dg) {
          mkP(8, col, col, 1, 0.14); setRef(mkP(4.5, toneVar("surface"), col, 2.2), nd);
          const hit = mkP(22, "transparent", "none", 0); sa(hit, "data-drag-node", nd.id); hit.style.cursor = "grab";
          hit.onpointerdown = (e) => { if (hooks?.canDrag && !hooks.canDrag()) return; e.stopPropagation(); drag = true; dragId = nd.id; try { svg.setPointerCapture(e.pointerId); } catch { /* ignore */ } };
        } else setRef(mkP(3.5, col, col, 1.5), nd);
        if (nd.label) {
          let nx = px - cx0, ny = py - cy0;
          if (ab(py - ayA) <= 8 && ab(ny) < 12) { nx = 0; ny = -1; }
          else if (ab(px - axA) <= 8 && ab(nx) < 12) { nx = 1; ny = 0; }
          lbls.push({ id: "pt_" + nd.id, text: nd.label, ax: px, ay: py, nx, ny });
        }
      }
      mounted = drawPlacedLabels(svg, gL, lbls, segs, vt.w, vt.h, drag, false, prevP, wCache, mounted);
      svg.append(gP, gL);
      hooks?.onRender?.(svg, vt, sl);
      ch[10](); ch[11]();
    };

    solve(); render(); ch[12]();
  }
  return { destroy: ch[15], setParams: (v) => !plan.cy && ch[13](undefined, v), getState: () => ({ ...ps }) };
}
