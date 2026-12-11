/**
 * Safe zero-eval recursive-descent mathematical expression compiler & calculus helpers
 * for Lucern's Interactive Math Lab 2.0 (`deeptutor.visualization/v1` + v2 extensions).
 *
 * Security & correctness guarantees (ADR-LAB-2.0):
 * - Zero `eval` / `Function` / prototype-chain lookups (`Map` + `Object.hasOwn`).
 * - Hard anti-DoS budgets: max length 256, max tokens 160, max depth 24, max AST nodes 128,
 *   `abs(exp) <= 128`, non-finite outputs coerced to `NaN`.
 * - Proper scientific notation lookahead (`2e-x` -> `2 * e - x`, not invalid literal).
 * - Exact zero-denominator check with finite overflow guard (`1e-7 / 1e-13 === 1e6`).
 * - Lightweight LaTeX normalization + learner-friendly structured diagnostics.
 * - Deterministic cross-engine `log()` translator (`D-LAB-1`: `log(x)=log10`, `ln(x)=ln`).
 */

import {
  compileScalarMathExprDetailed,
  finiteOrNaN,
  MATH_EXPR_LIMITS,
  tokenizeScalarMath,
  type CompiledMathFn,
  type CompileMathExprDetailedResult,
  type MathExprError,
  type MathExprErrorCode,
} from "./math-expr-core";

export {
  MATH_EXPR_LIMITS,
  type CompiledMathFn,
  type CompileMathExprDetailedResult,
  type MathExprError,
  type MathExprErrorCode,
};

export interface MathLabView {
  x_min: number;
  x_max: number;
  y_min: number;
  y_max: number;
}

export interface MathLabParam {
  name: string;
  label: string;
  min: number;
  max: number;
  step: number;
  initial: number;
}

export interface MathLabFunctionSpec {
  expr: string;
  label?: string;
  color?: string;
}

export interface MathLabVectorSpec {
  x: string | number;
  y: string | number;
  label?: string;
  color?: string;
}

export interface MathLabParametricSpec {
  x_expr: string;
  y_expr: string;
  t_min?: number;
  t_max?: number;
  steps?: number;
  label?: string;
  color?: string;
}

export interface MathLabPolarSpec {
  r_expr: string;
  theta_min?: number;
  theta_max?: number;
  steps?: number;
  label?: string;
  color?: string;
}

export interface MathLabSeriesSpec {
  enabled?: boolean;
  kind: "taylor" | "fourier";
  func_index?: number;
  expr?: string;
  center?: number;
  order: number;
  period?: number;
  label?: string;
  color?: string;
}

export interface MathLabMatrixSpec {
  enabled?: boolean;
  entries: [[string | number, string | number], [string | number, string | number]];
  show_grid?: boolean;
  show_eigenvectors?: boolean;
  label?: string;
}

export interface MathLabVectorFieldSpec {
  enabled?: boolean;
  dx_expr: string;
  dy_expr: string;
  grid?: number;
  label?: string;
  color?: string;
}

export interface MathLabPayload {
  view: MathLabView;
  params?: MathLabParam[];
  functions?: MathLabFunctionSpec[];
  vectors?: MathLabVectorSpec[];
  tangent?: {
    enabled: boolean;
    func_index?: number;
    initial_x?: number;
    show_derivative?: boolean;
    secant_h?: number | null;
  };
  integral?: {
    enabled: boolean;
    func_index?: number;
    from?: number;
    to?: number;
    riemann_rule?: "none" | "left" | "mid" | "right" | "trapezoid";
    riemann_n?: number;
  };
  parametric?: MathLabParametricSpec[];
  polar?: MathLabPolarSpec[];
  series?: MathLabSeriesSpec;
  matrix?: MathLabMatrixSpec;
  vector_field?: MathLabVectorFieldSpec;
}

export type MathLabPayloadV2 = MathLabPayload;

/** Find matching closing brace starting at `openIdx` (which must point to `{`). */
function findMatchingBrace(input: string, openIdx: number): number {
  let depth = 0;
  for (let i = openIdx; i < input.length; i++) {
    const ch = input[i];
    if (ch === "{") depth++;
    else if (ch === "}") {
      depth--;
      if (depth === 0) return i;
    }
  }
  return -1;
}

/**
 * Normalize common textbook LaTeX and Unicode math notation into safe math-lab
 * expression syntax (e.g. `\frac{\sin^2(x)}{\sqrt{x+1}}`, `e^{-x^2}`, `2\pi \cdot x`, `|x|`).
 */
export function normalizeLatexMathInput(raw: string): string {
  let s = String(raw ?? "").trim();
  if (!s) return "";

  // Strip surrounding TeX math delimiters
  if (s.startsWith("$$") && s.endsWith("$$") && s.length > 4) {
    s = s.slice(2, -2).trim();
  } else if (s.startsWith("$") && s.endsWith("$") && s.length > 2) {
    s = s.slice(1, -1).trim();
  } else if (s.startsWith("\\(") && s.endsWith("\\)") && s.length > 4) {
    s = s.slice(2, -2).trim();
  } else if (s.startsWith("\\[") && s.endsWith("\\]") && s.length > 4) {
    s = s.slice(2, -2).trim();
  }

  // Strip presentation spacing / sizing / MathLive placeholder commands
  s = s
    .replace(/\\placeholder\{[^{}]*\}/g, "")
    .replace(/\\exponentialE\b/g, "e")
    .replace(/\\operatorname\{([A-Za-z]+)\}/g, "\\$1")
    .replace(/\\(?:left|right|big|Big|bigg|Bigg)\b/g, "")
    .replace(/\\(?:,|;|!|:|quad|qquad|displaystyle|textstyle)\b/g, " ")
    .replace(/\\text\{([^{}]*)\}/g, "$1")
    .replace(/\\mathrm\{([^{}]*)\}/g, "$1");

  // Unicode operators & Greek symbols emitted by MathLive / symbol palette
  s = s
    .replace(/[·⋅×]/g, "*")
    .replace(/\\(?:cdot|times)\b/g, "*")
    .replace(/[÷]/g, "/")
    .replace(/\\div\b/g, "/")
    .replace(/[−–—]/g, "-")
    .replace(/π/g, "pi")
    .replace(/\\pi\b/g, "pi")
    .replace(/θ/g, "theta")
    .replace(/\\theta\b/g, "theta")
    .replace(/\\(?:varphi|phi)\b|φ/g, "phi")
    .replace(/\\omega\b|ω/g, "omega")
    .replace(/\\sigma\b|σ/g, "sigma")
    .replace(/\\mu\b|μ/g, "mu")
    .replace(/\\alpha\b|α/g, "alpha")
    .replace(/\\beta\b|β/g, "beta")
    .replace(/\\gamma\b|γ/g, "gamma")
    .replace(/\\lambda\b|λ/g, "lambda")
    .replace(/\\tau\b|τ/g, "tau")
    .replace(/\\zeta\b|ζ/g, "zeta")
    .replace(/²/g, "^2")
    .replace(/³/g, "^3")
    .replace(/\*\*/g, "^");

  // Expand \frac{A}{B} (supports nested braces, bounded iterations)
  for (let guard = 0; guard < 16; guard++) {
    const idx = s.indexOf("\\frac");
    if (idx === -1) break;
    let cursor = idx + 5;
    while (cursor < s.length && /\s/.test(s[cursor])) cursor++;
    if (s[cursor] !== "{") break;
    const endA = findMatchingBrace(s, cursor);
    if (endA === -1) break;
    let next = endA + 1;
    while (next < s.length && /\s/.test(s[next])) next++;
    if (s[next] !== "{") break;
    const endB = findMatchingBrace(s, next);
    if (endB === -1) break;
    const num = s.slice(cursor + 1, endA);
    const den = s.slice(next + 1, endB);
    s = `${s.slice(0, idx)}((${num})/(${den}))${s.slice(endB + 1)}`;
  }

  // Expand \sqrt[n]{A} and \sqrt{A}
  for (let guard = 0; guard < 16; guard++) {
    const idx = s.indexOf("\\sqrt");
    if (idx === -1) break;
    let cursor = idx + 5;
    while (cursor < s.length && /\s/.test(s[cursor])) cursor++;
    let rootN = "";
    if (s[cursor] === "[") {
      const closeBracket = s.indexOf("]", cursor + 1);
      if (closeBracket === -1) break;
      rootN = s.slice(cursor + 1, closeBracket).trim();
      cursor = closeBracket + 1;
      while (cursor < s.length && /\s/.test(s[cursor])) cursor++;
    }
    if (s[cursor] !== "{") break;
    const endBody = findMatchingBrace(s, cursor);
    if (endBody === -1) break;
    const body = s.slice(cursor + 1, endBody);
    const replacement = rootN ? `((${body})^(1/(${rootN})))` : `sqrt(${body})`;
    s = `${s.slice(0, idx)}${replacement}${s.slice(endBody + 1)}`;
  }

  // Convert trig/log powers such as \sin^{2}(x), \sin^2(x), or sin^2(x) -> (sin(x))^2
  s = s.replace(
    /\\?(sin|cos|tan|sinh|cosh|tanh|ln|log)\s*\^\s*(\{[^}]+\}|[0-9]+)\s*\(([^()]+)\)/g,
    (_m, fn: string, exp: string, arg: string) => {
      const cleanExp = exp.startsWith("{") && exp.endsWith("}") ? `(${exp.slice(1, -1)})` : exp;
      return `(${fn}(${arg}))^${cleanExp}`;
    },
  );
  s = s.replace(
    /\\?(sin|cos|tan|sinh|cosh|tanh|ln|log)\s*\^\s*(\{[^}]+\}|[0-9]+)\s*([a-zA-Z])\b/g,
    (_m, fn: string, exp: string, arg: string) => {
      const cleanExp = exp.startsWith("{") && exp.endsWith("}") ? `(${exp.slice(1, -1)})` : exp;
      return `(${fn}(${arg}))^${cleanExp}`;
    },
  );

  // Normalize standard LaTeX math function commands
  s = s
    .replace(/\\arcsin\b/g, "asin")
    .replace(/\\arccos\b/g, "acos")
    .replace(/\\arctan\b/g, "atan")
    .replace(/\\(sin|cos|tan|sinh|cosh|tanh|exp|ln|log|abs)\b/g, "$1");

  // Convert e^{...} -> exp(...) and general ^{...} -> ^(...)
  for (let guard = 0; guard < 16; guard++) {
    const match = s.match(/\be\^\{/);
    if (!match || match.index === undefined) break;
    const openBrace = match.index + match[0].length - 1;
    const closeBrace = findMatchingBrace(s, openBrace);
    if (closeBrace === -1) break;
    const inner = s.slice(openBrace + 1, closeBrace);
    s = `${s.slice(0, match.index)}exp(${inner})${s.slice(closeBrace + 1)}`;
  }

  for (let guard = 0; guard < 24; guard++) {
    const idx = s.indexOf("^{");
    if (idx === -1) break;
    const closeBrace = findMatchingBrace(s, idx + 1);
    if (closeBrace === -1) break;
    const inner = s.slice(idx + 2, closeBrace);
    s = `${s.slice(0, idx)}^(${inner})${s.slice(closeBrace + 1)}`;
  }

  // Convert remaining simple brace groups {x} -> (x)
  s = s.replace(/\{([^{}]*)\}/g, "($1)");

  // Convert simple non-nested |expr| -> abs(expr)
  if (s.includes("|")) {
    s = s.replace(/\|([^|]+)\|/g, "abs($1)");
  }

  // Convert bare trig/log followed by single symbol, e.g. "sin x" -> "sin(x)"
  s = s.replace(
    /\b(sin|cos|tan|asin|acos|atan|sinh|cosh|tanh|exp|ln|log|sqrt)\s+([a-zA-Z]|pi|theta)(?![a-zA-Z0-9_(])/g,
    "$1($2)",
  );

  return s.replace(/\s+/g, " ").trim();
}

/**
 * Strip leading `y = ...` or `f(x) = ...` assignment prefix when plotting a single formula.
 */
export function extractPlottableExpression(raw: string): string {
  const normalized = normalizeLatexMathInput(raw);
  const assignMatch = normalized.match(/^(?:[a-zA-Z]\s*(?:\(\s*[a-zA-Z]\s*\))?\s*=)\s*(.+)$/);
  return assignMatch ? assignMatch[1].trim() : normalized;
}

export function compileSafeMathExprDetailed(
  rawExpr: string | number,
): CompileMathExprDetailedResult {
  if (typeof rawExpr === "number") {
    return compileScalarMathExprDetailed(rawExpr);
  }
  return compileScalarMathExprDetailed(normalizeLatexMathInput(rawExpr));
}

export function compileSafeMathExpr(rawExpr: string | number): CompiledMathFn {
  const result = compileSafeMathExprDetailed(rawExpr);
  if (!result.ok) {
    throw new Error(result.error.message);
  }
  return result.fn;
}

/**
 * Translate a safe Math Lab expression into unambiguous Python/SymPy syntax (D-LAB-1):
 * - Single-argument `log(u)` -> `log10(u)` (matching Math Lab's base-10 convention)
 * - Two-argument `log(u, b)` -> `log(u, b)`
 * - `ln(u)` -> `log(u)` (natural log in SymPy / math)
 * - `^` -> `**`
 * - Explicit `*` for implicit multiplication (`2x` -> `2*x`)
 */
export function translateMathExprForPython(rawExpr: string): string {
  const tokens = tokenizeScalarMath(normalizeLatexMathInput(rawExpr));
  const parts: string[] = [];

  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    if (tok.kind === "num") {
      parts.push(String(tok.value));
    } else if (tok.kind === "op") {
      parts.push(tok.op === "^" ? "**" : (tok.op ?? ""));
    } else if (tok.kind === "lparen") {
      parts.push("(");
    } else if (tok.kind === "rparen") {
      parts.push(")");
    } else if (tok.kind === "comma") {
      parts.push(", ");
    } else if (tok.kind === "id") {
      const name = tok.name ?? "";
      if (name === "ln") {
        parts.push("log");
      } else if (name === "log" && tokens[i + 1]?.kind === "lparen") {
        // Count top-level commas inside this log(...) call
        let parenDepth = 0;
        let topCommas = 0;
        for (let k = i + 1; k < tokens.length; k++) {
          const inner = tokens[k];
          if (inner.kind === "lparen") parenDepth++;
          else if (inner.kind === "rparen") {
            parenDepth--;
            if (parenDepth === 0) break;
          } else if (inner.kind === "comma" && parenDepth === 1) {
            topCommas++;
          }
        }
        parts.push(topCommas === 0 ? "log10" : "log");
      } else {
        parts.push(name);
      }
    }
  }
  return parts.join("");
}

export function numericalDerivative(
  fn: (x: number) => number,
  x0: number,
  h = 1e-5,
): number {
  const yPlus = fn(x0 + h);
  const yMinus = fn(x0 - h);
  return finiteOrNaN((yPlus - yMinus) / (2 * h));
}

export function numericalDefiniteIntegral(
  fn: (x: number) => number,
  from: number,
  to: number,
  steps = 120,
): number {
  if (!Number.isFinite(from) || !Number.isFinite(to) || Math.abs(to - from) < 1e-9) {
    return 0;
  }
  const sign = to >= from ? 1 : -1;
  const a = Math.min(from, to);
  const b = Math.max(from, to);
  const n = Math.max(8, steps % 2 === 0 ? steps : steps + 1);
  const dx = (b - a) / n;
  let sum = 0;
  for (let i = 0; i < n; i++) {
    const x1 = a + i * dx;
    const x2 = x1 + dx;
    const xm = 0.5 * (x1 + x2);
    const f1 = fn(x1);
    const fm = fn(xm);
    const f2 = fn(x2);
    if (Number.isFinite(f1) && Number.isFinite(fm) && Number.isFinite(f2)) {
      sum += ((f1 + 4 * fm + f2) * dx) / 6;
    }
  }
  return finiteOrNaN(sign * sum);
}

export function computeNiceTicks(min: number, max: number, targetCount = 7): number[] {
  const span = max - min;
  if (!Number.isFinite(span) || span <= 0) return [0];
  const rawStep = span / Math.max(2, targetCount);
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const norm = rawStep / mag;
  const step =
    norm < 1.5 ? 1 * mag : norm < 3.5 ? 2 * mag : norm < 7.5 ? 5 * mag : 10 * mag;
  const first = Math.ceil(min / step) * step;
  const ticks: number[] = [];
  for (let v = first; v <= max + step * 1e-6 && ticks.length < 32; v += step) {
    ticks.push(Math.abs(v) < step * 1e-9 ? 0 : Number(v.toPrecision(10)));
  }
  return ticks;
}
