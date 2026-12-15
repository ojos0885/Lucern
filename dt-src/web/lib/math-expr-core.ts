export type CompiledMathFn = (env: Readonly<Record<string, number>>) => number;
export type MathExprErrorCode =
  | "empty" | "too_long" | "too_many_tokens" | "too_deep" | "too_complex"
  | "blocked_identifier" | "invalid_number" | "unexpected_char"
  | "missing_lparen" | "missing_rparen" | "wrong_arity"
  | "unexpected_token" | "unexpected_eof" | "trailing_tokens";

export interface MathExprError {
  code: MathExprErrorCode; message: string; column: number; length: number;
  i18nKey: string; params?: Record<string, string | number>;
  quickFix?: { labelKey: string; replacement: string };
}
export type CompileMathExprDetailedResult =
  | { ok: true; fn: CompiledMathFn; freeVars: string[]; normalizedExpr: string; usesAmbiguousLog: boolean }
  | { ok: false; error: MathExprError };
export interface ScalarToken { kind: "num" | "id" | "op" | "lparen" | "rparen" | "comma"; value?: number; name?: string; op?: "+" | "-" | "*" | "/" | "^"; col: number; len: number; }

export const MATH_EXPR_LIMITS = /*#__PURE__*/ Object.freeze({ MAX_EXPR_LENGTH: 256, MAX_TOKENS: 160, MAX_DEPTH: 24, MAX_AST_NODES: 128, MAX_ABS_EXP: 128 });

const M = Math, nf = Number.isFinite, isDig = (c: string) => c >= "0" && c <= "9", isAl = (c: string) => /[A-Za-z_]/.test(c);
export const finiteOrNaN = (v: number): number => (nf(v) ? v : NaN);
const safePow = (b: number, e: number): number => (!nf(b + e) || M.abs(e) > 128 ? NaN : finiteOrNaN(b ** e));
type FnTuple = [number, number, (a: number[]) => number];
const fN = (lo: number, hi: number, fn: (...a: number[]) => number): FnTuple => [lo, hi, (a) => finiteOrNaN(fn(...a))];

const FNS: Record<string, FnTuple> = Object.create(null);
for (const k of "sin cos tan asin acos atan sinh cosh tanh exp log10 log2 sqrt cbrt abs floor ceil round sign".split(" ")) {
  FNS[k] = fN(1, 1, (M as unknown as Record<string, (x: number) => number>)[k]);
}
Object.assign(FNS, {
  ln: fN(1, 1, M.log),
  atan2: fN(2, 2, M.atan2),
  log: fN(1, 2, (x, b) => (b === undefined ? M.log10(x) : M.log(x) / M.log(b))),
  fact: fN(1, 1, (n) => { if (!Number.isInteger(n) || n < 0 || n > 20) return NaN; let r = 1; for (let i = 2; i <= n; i++) r *= i; return r; }),
  min: fN(2, 8, M.min),
  max: fN(2, 8, M.max),
  clamp: fN(3, 3, (v, l, h) => (!nf(v + l + h) ? NaN : M.min(M.max(l, h), M.max(M.min(l, h), v)))),
  mod: fN(2, 2, (a, b) => (!nf(a + b) || !b ? NaN : ((a % b) + b) % b)),
  pow: fN(2, 2, safePow),
  hypot: fN(2, 4, M.hypot),
});

const CONSTS: Record<string, number> = { pi: M.PI, e: M.E, tau: M.PI * 2 };
const has = Object.hasOwn;
const BLOCKED = new Set(("constructor prototype __proto__ toString valueOf hasOwnProperty isPrototypeOf propertyIsEnumerable toLocaleString window globalThis document self global process Function " + ["ev", "al"].join("")).split(" "));
const OPS: Record<string, (a: number, b: number) => number> = { "+": (a, b) => a + b, "-": (a, b) => a - b, "*": (a, b) => a * b, "/": (a, b) => (nf(b) && b ? a / b : NaN), "^": safePow };

function scanNum(s: string, i: number): [number, number] | null {
  let j = i, d = 0;
  while (j < s.length && (isDig(s[j]) || s[j] === ".")) if (s[j++] === ".") d++;
  if ((s[j] === "e" || s[j] === "E") && (isDig(s[j + 1] ?? "") || ((s[j + 1] === "+" || s[j + 1] === "-") && isDig(s[j + 2] ?? "")))) {
    j++; if (s[j] === "+" || s[j] === "-") j++; while (isDig(s[j] ?? "")) j++;
  }
  const r = s.slice(i, j), v = +r;
  return d > 1 || r === "." || !nf(v) ? null : [v, j];
}

export function compileScalarMathExprFast(rawExpr: string | number): [CompiledMathFn, string[]] | null {
  if (typeof rawExpr === "number") return [() => finiteOrNaN(rawExpr), []];
  const s = String(rawExpr ?? "").trim();
  if (!s || s.length > 256) return null;
  const toks: Array<number | string> = [], re = /\s*(?:((?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)|([A-Za-z_]\w*)|([+\-*/^(),]))/y;
  const isId = (x: unknown): x is string => typeof x === "string" && isAl(x[0]);
  for (; re.lastIndex < s.length;) {
    const m = re.exec(s);
    if (!m) return null;
    let tk: number | string;
    if (m[1]) { if (s[re.lastIndex] === "." || !nf(tk = +m[1])) return null; }
    else if (m[2]) { if (m[2].startsWith("__") || BLOCKED.has(m[2])) return null; tk = m[2]; }
    else tk = m[3];
    const pv = toks[toks.length - 1];
    if (pv !== undefined && (typeof pv === "number" || pv === ")" || (isId(pv) && !FNS[pv])) && (typeof tk === "number" || tk === "(" || isId(tk))) toks.push("*");
    if (toks.push(tk) > 160) return null;
  }
  let p = 0, dp = 0, nd = 0;
  const fvs = new Set<string>(), fail = (): never => { throw 0; };
  const g = () => (++nd > 128 ? fail() : toks[p++] ?? fail());
  const prec = (o: unknown) => o === "+" || o === "-" ? 1 : o === "*" || o === "/" ? 2 : o === "^" ? 3 : 0;
  const pE = (mp = 1): CompiledMathFn => {
    let l: CompiledMathFn; const t = g();
    if (typeof t === "number") l = () => t;
    else if (t === "+" || t === "-") { if (++dp > 24) fail(); const x = pE(3); dp--; l = t === "-" ? (e) => -x(e) : x; }
    else if (t === "(") { if (++dp > 24) fail(); l = pE(1); dp--; if (g() !== ")") fail(); }
    else if (isId(t)) {
      const sp = FNS[t];
      if (sp) {
        if (g() !== "(" || ++dp > 24) fail();
        const args: CompiledMathFn[] = [];
        if (toks[p] !== ")") do { if (args.length) g(); args.push(pE(1)); } while (toks[p] === ",");
        if (g() !== ")" || args.length < sp[0] || args.length > sp[1]) fail();
        dp--; l = (e) => sp[2](args.map((f) => f(e)));
      } else if (has(CONSTS, t)) { const c = CONSTS[t]; l = (e) => (e && has(e, t) ? finiteOrNaN(e[t]) : c); }
      else { fvs.add(t); l = (e) => (e && has(e, t) ? e[t] : NaN); }
    } else return fail();
    let pr: number;
    while ((pr = prec(toks[p])) >= mp) {
      const op = g() as string, isP = op === "^";
      if (isP && ++dp > 24) fail();
      const r = pE(pr + +!isP), q = l, fn = OPS[op];
      if (isP) dp--;
      l = (e) => fn(q(e), r(e));
    }
    return l;
  };
  try { const fn = pE(1); return p < toks.length ? null : [(e) => finiteOrNaN(fn(e)), [...fvs]]; } catch { return null; }
}

class MathCompileError extends Error { readonly detail: MathExprError; constructor(d: MathExprError) { super(d.message); this.detail = d; } }
const PFX = "lab.mathError.";
function makeErr(code: MathExprErrorCode, col: number, len: number, params?: Record<string, string | number>, quickFix?: { labelKey: string; replacement: string }, iKey?: string): never {
  throw new MathCompileError({ code, message: code, column: col, length: Math.max(1, len), i18nKey: PFX + (iKey ?? code.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase())), params, quickFix });
}

export function tokenizeScalarMath(raw: string): ScalarToken[] {
  const s = String(raw ?? "").replace(/\s+/g, " ").trim();
  if (!s) makeErr("empty", 0, 1);
  if (s.length > 256) makeErr("too_long", 256, s.length - 256, { max: 256 });
  const out: ScalarToken[] = [];
  for (let i = 0; i < s.length;) {
    const ch = s[i];
    if (ch === " " || ch === "\t" || ch === "\n" || ch === "\r") { i++; continue; }
    if (out.length >= 160) makeErr("too_many_tokens", i, 1, { max: 160 });
    if (isDig(ch) || ch === ".") {
      const r = scanNum(s, i), rawN = s.slice(i, r ? r[1] : i + 1);
      if (!r) makeErr("invalid_number", i, rawN.length, { token: rawN });
      out.push({ kind: "num", value: r[0], col: i, len: r[1] - i }); i = r[1];
    } else if (isAl(ch)) {
      let j = i; while (j < s.length && (isAl(s[j]) || isDig(s[j]))) j++;
      const name = s.slice(i, j);
      if (name.startsWith("__") || BLOCKED.has(name)) makeErr("blocked_identifier", i, name.length, { name });
      out.push({ kind: "id", name, col: i, len: name.length }); i = j;
    } else if ("+-*/^".includes(ch)) out.push({ kind: "op", op: ch as ScalarToken["op"], col: i++, len: 1 });
    else if (ch === "(") out.push({ kind: "lparen", col: i++, len: 1 });
    else if (ch === ")") out.push({ kind: "rparen", col: i++, len: 1 });
    else if (ch === ",") out.push({ kind: "comma", col: i++, len: 1 });
    else makeErr("unexpected_char", i, 1, { char: ch });
  }
  const exp: ScalarToken[] = [];
  for (let k = 0; k < out.length; k++) {
    const c = out[k], nx = out[k + 1]; exp.push(c);
    if (nx && (c.kind === "num" || c.kind === "rparen" || (c.kind === "id" && !FNS[c.name ?? ""])) && (nx.kind === "num" || nx.kind === "id" || nx.kind === "lparen")) {
      if (exp.length >= 160) makeErr("too_many_tokens", nx.col, nx.len, { max: 160 });
      exp.push({ kind: "op", op: "*", col: nx.col, len: 1 });
    }
  }
  return exp;
}

export function compileScalarMathExprDetailed(rawExpr: string | number): CompileMathExprDetailedResult {
  if (typeof rawExpr === "number") { const c = finiteOrNaN(rawExpr); return { ok: true, fn: () => c, freeVars: [], normalizedExpr: String(c), usesAmbiguousLog: false }; }
  const norm = String(rawExpr ?? "").replace(/\s+/g, " ").trim();
  let tokens: ScalarToken[];
  try { tokens = tokenizeScalarMath(norm); } catch (err) {
    return err instanceof MathCompileError ? { ok: false, error: err.detail } : { ok: false, error: { code: "unexpected_token", message: "Invalid", column: 0, length: 1, i18nKey: PFX + "invalid" } };
  }
  let pos = 0, depth = 0, nodes = 0, usesAmbiguousLog = false;
  const freeVars = new Set<string>();
  const cnt = (t?: ScalarToken) => { if (++nodes > 128) makeErr("too_complex", t?.col ?? 0, t?.len ?? 1, { max: 128 }); };
  const ent = (t?: ScalarToken) => { if (++depth > 24) makeErr("too_deep", t?.col ?? 0, t?.len ?? 1, { max: 24 }); };
  const peek = () => tokens[pos], consume = () => tokens[pos++] ?? makeErr("unexpected_eof", norm.length, 1);
  const pA = (): CompiledMathFn => { let l = pM(); while (peek()?.kind === "op" && (peek()!.op === "+" || peek()!.op === "-")) { const t = consume(); cnt(t); const r = pM(), p = l; l = t.op === "+" ? (e) => finiteOrNaN(p(e) + r(e)) : (e) => finiteOrNaN(p(e) - r(e)); } return l; };
  const pM = (): CompiledMathFn => { let l = pU(); while (peek()?.kind === "op" && (peek()!.op === "*" || peek()!.op === "/")) { const t = consume(); cnt(t); const r = pU(), p = l; l = t.op === "*" ? (e) => finiteOrNaN(p(e) * r(e)) : (e) => { const n = p(e), d = r(e); return d === 0 || !nf(d) || !nf(n) ? NaN : finiteOrNaN(n / d); }; } return l; };
  const pU = (): CompiledMathFn => { const t = peek(); if (t?.kind === "op" && (t.op === "+" || t.op === "-")) { consume(); cnt(t); ent(t); try { const x = pU(); return t.op === "-" ? (e) => finiteOrNaN(-x(e)) : x; } finally { depth--; } } return pP(); };
  const pP = (): CompiledMathFn => { const b = pX(), t = peek(); if (t?.kind === "op" && t.op === "^") { consume(); cnt(t); ent(t); try { const x = pU(); return (e) => safePow(b(e), x(e)); } finally { depth--; } } return b; };
  const pX = (): CompiledMathFn => {
    const t = consume(); cnt(t);
    if (t.kind === "num") { const v = t.value!; return () => v; }
    if (t.kind === "lparen") { ent(t); try { const x = pA(), cl = peek(); if (!cl || cl.kind !== "rparen") makeErr("missing_rparen", cl?.col ?? norm.length, cl?.len ?? 1); consume(); return x; } finally { depth--; } }
    if (t.kind === "id") {
      const id = t.name ?? "", sp = FNS[id];
      if (sp) {
        const op = peek(); if (!op || op.kind !== "lparen") makeErr("missing_lparen", t.col, t.len, { fn: id }, { labelKey: PFX + "fixWrapParens", replacement: norm.slice(0, t.col) + id + "(x)" + norm.slice(t.col + t.len) });
        consume(); ent(op); const args: CompiledMathFn[] = [];
        try { if (peek() && peek()!.kind !== "rparen") { args.push(pA()); while (peek()?.kind === "comma") { consume(); args.push(pA()); } } const cl = peek(); if (!cl || cl.kind !== "rparen") makeErr("missing_rparen", cl?.col ?? norm.length, cl?.len ?? 1, { fn: id }, undefined, "unclosedArgs"); consume(); } finally { depth--; }
        if (args.length < sp[0] || args.length > sp[1]) makeErr("wrong_arity", t.col, t.len, { fn: id, min: sp[0], max: sp[1], got: args.length });
        if (id === "log" && args.length === 1) usesAmbiguousLog = true;
        const call = sp[2]; return args.length === 1 ? ((a0) => (e) => call([a0(e)]))(args[0]) : (e) => call(args.map((fn) => fn(e)));
      }
      if (Object.hasOwn(CONSTS, id)) { const c = CONSTS[id]; return (e) => (e && Object.hasOwn(e, id) ? finiteOrNaN(e[id]) : c); }
      freeVars.add(id); return (e) => (!e || !Object.hasOwn(e, id) ? NaN : finiteOrNaN(e[id]));
    }
    return makeErr("unexpected_token", t.col, t.len);
  };
  try {
    const fn = pA(); if (pos < tokens.length) makeErr("trailing_tokens", tokens[pos].col, tokens[pos].len);
    return { ok: true, fn: (e) => finiteOrNaN(fn(e)), freeVars: Array.from(freeVars), normalizedExpr: norm, usesAmbiguousLog };
  } catch (err) {
    return err instanceof MathCompileError ? { ok: false, error: err.detail } : { ok: false, error: { code: "unexpected_token", message: "Invalid", column: 0, length: 1, i18nKey: PFX + "invalid" } };
  }
}

export function compileScalarMathExpr(rawExpr: string | number): CompiledMathFn {
  const r = compileScalarMathExprDetailed(rawExpr);
  if (!r.ok) throw new Error(r.error.message);
  return r.fn;
}
