/**
 * Academic LaTeX formatting utilities for Interactive Learning Lab 2.0.
 *
 * Converts plain algebraic expressions (e.g. `a * x^2 + b * x`, `R / (2 * sqrt(L / C))`)
 * and mixed LaTeX/text labels into publication-grade KaTeX source so every formula
 * across Mode A (Math), Mode B (Reactive STEM), Mode C (Pyodide), and Offline SymPy
 * renders through Lucern's 4-layer academic math pipeline instead of raw monospace text.
 */

const SYMBOL_LATEX_MAP: Readonly<Record<string, string>> = {
  alpha: "\\alpha",
  beta: "\\beta",
  gamma: "\\gamma",
  delta: "\\delta",
  epsilon: "\\varepsilon",
  zeta: "\\zeta",
  eta: "\\eta",
  theta: "\\theta",
  lambda: "\\lambda",
  mu: "\\mu",
  pi: "\\pi",
  rho: "\\rho",
  sigma: "\\sigma",
  tau: "\\tau",
  phi: "\\varphi",
  psi: "\\psi",
  omega: "\\omega",
  w0: "\\omega_0",
  x0: "x_0",
  y0: "y_0",
  N0: "N_0",
  z1: "z_1",
  p1: "p_1",
  f1: "f_1",
  f2: "f_2",
  f3: "f_3",
  f4: "f_4",
  f5: "f_5",
  m11: "a_{11}",
  m12: "a_{12}",
  m21: "a_{21}",
  m22: "a_{22}",
  t_star: "t^*",
  max_dN: "N'(t^*)",
  se: "\\mathrm{SE}",
  margin: "\\mathrm{margin}",
  inf: "\\infty",
  oo: "\\infty",
};

const UNICODE_SYMBOL_MAP: Readonly<Record<string, string>> = {
  "α": "\\alpha",
  "β": "\\beta",
  "γ": "\\gamma",
  "δ": "\\delta",
  "ε": "\\varepsilon",
  "ζ": "\\zeta",
  "θ": "\\theta",
  "λ": "\\lambda",
  "μ": "\\mu",
  "π": "\\pi",
  "ρ": "\\rho",
  "σ": "\\sigma",
  "τ": "\\tau",
  "φ": "\\varphi",
  "ω": "\\omega",
  "Ω": "\\Omega",
  "∞": "\\infty",
  "x₀": "x_0",
  "ω₀": "\\omega_0",
  "N₀": "N_0",
  "z₁": "z_1",
  "p₁": "p_1",
  "a₁₁": "a_{11}",
  "a₁₂": "a_{12}",
  "a₂₁": "a_{21}",
  "a₂₂": "a_{22}",
};

const LATEX_FUNCS = new Set([
  "sin",
  "cos",
  "tan",
  "cot",
  "sec",
  "csc",
  "arcsin",
  "arccos",
  "arctan",
  "sinh",
  "cosh",
  "tanh",
  "ln",
  "log",
  "det",
  "max",
  "min",
]);

function stripOuterMathDelimiters(raw: string): string {
  return raw
    .trim()
    .replace(/^\$\$([\s\S]+)\$\$$/, "$1")
    .replace(/^\$([\s\S]+)\$$/, "$1")
    .replace(/^\\\[([\s\S]+)\\\]$/, "$1")
    .replace(/^\\\(([\s\S]+)\\\)$/, "$1")
    .trim();
}

function stripBalancedOuterParens(s: string): string {
  let out = s.trim();
  while (out.startsWith("(") && out.endsWith(")")) {
    let depth = 0;
    let wrapsWhole = true;
    for (let i = 0; i < out.length - 1; i++) {
      if (out[i] === "(") depth += 1;
      else if (out[i] === ")") {
        depth -= 1;
        if (depth === 0) {
          wrapsWhole = false;
          break;
        }
      }
    }
    if (!wrapsWhole) break;
    out = out.slice(1, -1).trim();
  }
  return out;
}

/** Find the closing `)` matching `openIdx` or -1 if unbalanced. */
function findMatchingParen(s: string, openIdx: number): number {
  let depth = 0;
  for (let i = openIdx; i < s.length; i++) {
    if (s[i] === "(") depth += 1;
    else if (s[i] === ")") {
      depth -= 1;
      if (depth === 0) return i;
    }
  }
  return -1;
}

/** Replace `fnName(arg)` with `transform(convertedArg)` respecting nested parentheses. */
function replaceFuncCall(
  input: string,
  fnName: string,
  transform: (inner: string) => string,
): string {
  const pattern = new RegExp(`\\b${fnName}\\s*\\(`, "g");
  let out = input;
  let guard = 0;
  while (guard < 24) {
    guard += 1;
    pattern.lastIndex = 0;
    const match = pattern.exec(out);
    if (!match) break;
    const openIdx = match.index + match[0].length - 1;
    const closeIdx = findMatchingParen(out, openIdx);
    if (closeIdx < 0) break;
    const inner = out.slice(openIdx + 1, closeIdx);
    const replacement = transform(inner);
    out = out.slice(0, match.index) + replacement + out.slice(closeIdx + 1);
  }
  return out;
}

/** Split `a + b` at top-level `+` or binary `-` (outside `()` and `{}`). */
function splitTopLevelAddSub(expr: string): Array<{ sign: string; term: string }> {
  const parts: Array<{ sign: string; term: string }> = [];
  let paren = 0;
  let brace = 0;
  let start = 0;
  let pendingSign = "";

  for (let i = 0; i < expr.length; i++) {
    const ch = expr[i];
    if (ch === "(") paren += 1;
    else if (ch === ")") paren = Math.max(0, paren - 1);
    else if (ch === "{") brace += 1;
    else if (ch === "}") brace = Math.max(0, brace - 1);
    else if (paren === 0 && brace === 0 && (ch === "+" || ch === "-")) {
      const before = expr.slice(start, i).trim();
      if (!before) {
        // Unary sign at start of expression
        continue;
      }
      // Do not split right after `*`, `/`, `^`, `,`, `=`, or scientific notation `1e-3`
      const prevChar = before[before.length - 1];
      if ("*/^,=(".includes(prevChar)) continue;
      if (/\d[eE]$/.test(before)) continue;
      parts.push({ sign: pendingSign, term: before });
      pendingSign = ch;
      start = i + 1;
    }
  }
  const tail = expr.slice(start).trim();
  if (tail) parts.push({ sign: pendingSign, term: tail });
  return parts;
}

/** Convert a multiplicative term containing `/` into `\frac{num}{den}` when clean. */
function convertTopLevelDivision(term: string): string {
  let paren = 0;
  let brace = 0;
  const slashIndices: number[] = [];
  for (let i = 0; i < term.length; i++) {
    const ch = term[i];
    if (ch === "(") paren += 1;
    else if (ch === ")") paren = Math.max(0, paren - 1);
    else if (ch === "{") brace += 1;
    else if (ch === "}") brace = Math.max(0, brace - 1);
    else if (ch === "/" && paren === 0 && brace === 0) {
      slashIndices.push(i);
    }
  }
  if (slashIndices.length !== 1) return term;
  const idx = slashIndices[0];
  const left = stripBalancedOuterParens(term.slice(0, idx));
  const right = stripBalancedOuterParens(term.slice(idx + 1));
  if (!left || !right) return term;
  return `\\frac{${convertSubExpr(left)}}{${convertSubExpr(right)}}`;
}

function convertPowers(expr: string): string {
  // Handle `^(...)` first so nested groups become `^{...}` cleanly
  let out = expr;
  let guard = 0;
  while (guard < 24) {
    guard += 1;
    const idx = out.indexOf("^(");
    if (idx < 0) break;
    const close = findMatchingParen(out, idx + 1);
    if (close < 0) break;
    const inner = convertSubExpr(out.slice(idx + 2, close));
    out = `${out.slice(0, idx)}^{${inner}}${out.slice(close + 1)}`;
  }
  // Handle simple exponents like `x^2`, `x^-1`, `e^-x`
  out = out.replace(/\^(-?[A-Za-z0-9]+)/g, "^{$1}");
  return out;
}

function convertSubExpr(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";

  // Handle top-level equation `lhs = rhs`
  let paren = 0;
  let brace = 0;
  for (let i = 0; i < trimmed.length; i++) {
    const ch = trimmed[i];
    if (ch === "(") paren += 1;
    else if (ch === ")") paren = Math.max(0, paren - 1);
    else if (ch === "{") brace += 1;
    else if (ch === "}") brace = Math.max(0, brace - 1);
    else if (
      ch === "=" &&
      paren === 0 &&
      brace === 0 &&
      trimmed[i - 1] !== "<" &&
      trimmed[i - 1] !== ">" &&
      trimmed[i - 1] !== "!" &&
      trimmed[i + 1] !== "="
    ) {
      const lhs = convertSubExpr(trimmed.slice(0, i));
      const rhs = convertSubExpr(trimmed.slice(i + 1));
      return `${lhs} = ${rhs}`;
    }
  }

  // Split by top-level `+` / `-` first so `a + b/c` renders as `a + \frac{b}{c}`
  const addTerms = splitTopLevelAddSub(trimmed);
  if (addTerms.length > 1) {
    return addTerms
      .map(({ sign, term }, i) => {
        const converted = convertSubExpr(term);
        if (i === 0) return sign ? `${sign}${converted}` : converted;
        return ` ${sign} ${converted}`;
      })
      .join("");
  }

  // Convert single top-level fraction cleanly
  const divConverted = convertTopLevelDivision(trimmed);
  if (divConverted !== trimmed) {
    return divConverted;
  }

  // Convert special functions recursively
  let out = trimmed;
  out = replaceFuncCall(out, "sqrt", (inner) => `\\sqrt{${convertSubExpr(inner)}}`);
  out = replaceFuncCall(out, "abs", (inner) => `\\left|${convertSubExpr(inner)}\\right|`);
  out = replaceFuncCall(out, "exp", (inner) => `e^{${convertSubExpr(stripBalancedOuterParens(inner))}}`);

  // Convert remaining parenthesized sub-expressions recursively if they contain `/`
  let scanIdx = 0;
  while (scanIdx < out.length) {
    const open = out.indexOf("(", scanIdx);
    if (open < 0) break;
    const close = findMatchingParen(out, open);
    if (close < 0) break;
    const inner = out.slice(open + 1, close);
    if (inner.includes("/") || inner.includes("sqrt(") || inner.includes("exp(") || inner.includes("abs(")) {
      const conv = convertSubExpr(inner);
      out = `${out.slice(0, open)}(${conv})${out.slice(close + 1)}`;
      scanIdx = open + conv.length + 2;
    } else {
      scanIdx = open + 1;
    }
  }

  // Powers (`**` -> `^`, then brace exponents)
  out = out.replace(/\*\*/g, "^");
  out = convertPowers(out);

  // Comparisons
  out = out.replace(/<=/g, " \\le ").replace(/>=/g, " \\ge ").replace(/!=/g, " \\neq ");

  // Identifiers -> standard math commands & Greek/subscript symbols
  out = out.replace(/(?<!\\)\b([A-Za-z][A-Za-z0-9_]*)\b/g, (word) => {
    if (LATEX_FUNCS.has(word)) return `\\${word}`;
    if (word === "tr") return "\\operatorname{tr}";
    if (Object.hasOwn(SYMBOL_LATEX_MAP, word)) return SYMBOL_LATEX_MAP[word];
    const subMatch = /^([A-Za-z])_([A-Za-z0-9]+)$/.exec(word);
    if (subMatch) return `${subMatch[1]}_{${subMatch[2]}}`;
    const numSubMatch = /^([A-Za-z])(\d+)$/.exec(word);
    if (numSubMatch) return `${numSubMatch[1]}_{${numSubMatch[2]}}`;
    return word;
  });

  // Replace Unicode math shorthands if present
  for (const [uni, tex] of Object.entries(UNICODE_SYMBOL_MAP)) {
    if (out.includes(uni)) {
      out = out.split(uni).join(tex);
    }
  }

  // Clean multiplication sign (`*` -> `\cdot ` or space before letter/backslash)
  out = out.replace(/\s*\*\s*/g, " \\cdot ");
  out = out.replace(/\s*·\s*/g, " \\cdot ");

  // Compact `\cdot` between a number/single letter and a variable or function (`2 \cdot x` -> `2x`, `a \cdot \sin` -> `a \sin`)
  out = out.replace(/(\b\d+(?:\.\d+)?|\b[a-zA-Z])\s*\\cdot\s*(?=\\[a-zA-Z]+|[a-zA-Z]\b)/g, "$1 ");

  // Textbook trig/hyperbolic powers: `\sin(x)^{2}` -> `\sin^{2}(x)`
  out = out.replace(
    /\\(sin|cos|tan|cot|sec|csc|sinh|cosh|tanh)\(([^()]+)\)\^(\{[^{}]+\}|[0-9]+)/g,
    "\\$1^$3($2)",
  );

  return out.replace(/\s{2,}/g, " ").trim();
}

/**
 * Convert an algebraic or LaTeX expression into clean KaTeX source (without `$` delimiters).
 */
export function labExprToLatex(raw: string): string {
  const cleaned = stripOuterMathDelimiters(String(raw ?? ""));
  if (!cleaned) return "";

  // If the input already uses explicit LaTeX commands, preserve it faithfully.
  if (/\\(?:frac|sqrt|int|sum|prod|lim|partial|sin|cos|tan|ln|log|exp|left|right|begin|cdot|times|alpha|beta|gamma|delta|theta|lambda|mu|pi|sigma|omega|varphi|phi|zeta|tau|vec|mathbf|bm|mathrm|text|operatorname|ce|pu|dv|pdv|dd|abs|norm|qty|comm|R|N|Z|C|Q|E)\b/.test(cleaned)) {
    return cleaned
      .replace(/\bf([1-5])\(x\)/g, "f_$1(x)")
      .replace(/\s*\*\s*/g, " \\cdot ")
      .replace(/\*\*/g, "^");
  }

  return convertSubExpr(cleaned);
}

/**
 * Format a parameter label or variable identifier as `$...$` text for `<InlineMathText>`.
 */
export function formatLabSymbolForInline(label: string, fallbackName?: string): string {
  const raw = String(label || fallbackName || "").trim();
  if (!raw) return "";
  if (raw.includes("$") || raw.includes("\\(") || raw.includes("\\[")) return raw;

  if (Object.hasOwn(UNICODE_SYMBOL_MAP, raw)) {
    return `$${UNICODE_SYMBOL_MAP[raw]}$`;
  }
  if (Object.hasOwn(SYMBOL_LATEX_MAP, raw)) {
    return `$${SYMBOL_LATEX_MAP[raw]}$`;
  }
  if (/^[A-Za-z](?:_[A-Za-z0-9]+|\d+)?$/.test(raw)) {
    return `$${labExprToLatex(raw)}$`;
  }
  return raw;
}

/**
 * Format a Lab curve/legend label for `<InlineMathText>` so both `$...$` presets
 * and raw expressions (including user-typed `\frac{\sin(x)}{x}`) render as KaTeX.
 */
export function formatLabLegendForInline(label: string): string {
  const trimmed = String(label ?? "").trim();
  if (!trimmed) return "";
  if (trimmed.includes("$") || trimmed.includes("\\(") || trimmed.includes("\\[")) {
    return trimmed;
  }
  // Plain English prose titles without math operators stay plain text
  if (/^[A-Za-z0-9\s&,-]+$/.test(trimmed) && !/[=^/*]/.test(trimmed)) {
    return trimmed;
  }
  // Named prefix like `Taylor P_n(x)` or `Fourier N=5`
  const prefixMatch = /^(Taylor|Fourier)\s+(.+)$/i.exec(trimmed);
  if (prefixMatch) {
    return `${prefixMatch[1]} $${labExprToLatex(prefixMatch[2])}$`;
  }
  return `$${labExprToLatex(trimmed)}$`;
}

/**
 * Format a reactive notebook output variable name as LaTeX (without `$`).
 */
export function formatLabVarLatex(name: string): string {
  const trimmed = String(name ?? "").trim();
  if (!trimmed) return "";
  if (Object.hasOwn(SYMBOL_LATEX_MAP, trimmed)) {
    return SYMBOL_LATEX_MAP[trimmed];
  }
  if (/^[A-Za-z]$/.test(trimmed)) return trimmed;
  const sub = /^([A-Za-z])(\d+)$/.exec(trimmed);
  if (sub) return `${sub[1]}_{${sub[2]}}`;
  const under = /^([A-Za-z])_([A-Za-z0-9]+)$/.exec(trimmed);
  if (under) return `${under[1]}_{${under[2]}}`;
  return `\\mathrm{${trimmed.replace(/_/g, "\\_")}}`;
}

// Keep the plotted point, inspector and tutor context at the same precision.
// For instance, f(2.5) = 0.625 and a tangent intercept of -3.125 must not
// become 0.63 and -3.13 when the student substitutes x back into the line.
export function formatTangentValue(value: number): string {
  const magnitude = Math.abs(value);
  if (magnitude === 0) return "0.00";
  if (magnitude < 0.0001) return value.toExponential(1);
  if (magnitude < 0.01) return value.toPrecision(2);
  return value.toFixed(3).replace(/(\.\d{2})0$/, "$1");
}

export function formatTangentEquation(point: {
  x0: number;
  y0: number;
  slope: number;
  intercept: number;
}): string {
  const { x0, y0, slope, intercept } = point;
  const m = formatTangentValue(slope);
  // Ignore only cancellation at the precision of the numerical derivative.
  const offset = Math.abs(intercept) < 1e-9 * Math.abs(y0) ? 0 : intercept;
  const b = formatTangentValue(offset);
  const discrepancy = Number(m) * Number(formatTangentValue(x0)) +
    Number(b) - Number(formatTangentValue(y0));
  // Allow numerical differentiation noise, but signal visible rounding.
  const rounded = Math.abs(discrepancy) > 1e-8 ||
    Math.abs(Number(m) - slope) > 1e-8 || Math.abs(Number(b) - intercept) > 1e-8;
  const relation = rounded ? "\\approx" : "=";
  const math = (v: string) => v.replace(/e\+?(-?\d+)$/i, "\\times 10^{$1}");
  const term = Number(b) === 0 ? "" : ` ${intercept < 0 ? "-" : "+"} ${math(b.replace(/^-/, ""))}`;
  const rhs = Number(m) === 0 ? math(b) : `${math(m)}x${term}`;
  return `$y ${relation} ${rhs}$`;
}

// Keep stored identifiers and saved slider values stable. Only the visual
// field translates a labelled parameter, in both directions.
export function mapLabParameterSymbols(
  input: string,
  params: readonly { name: string; label: string }[] | undefined,
  direction: "display" | "source",
): string {
  if (!params?.length) return input;
  let result = input;
  for (const [key, symbol, command] of [["m", "μ", "mu"], ["s", "σ", "sigma"], ["w", "ω", "omega"]]) {
    if (!params.some((p) => p.name === key && p.label === symbol) ||
        params.some((p) => p.name === command)) continue;
    result = direction === "display"
      ? result.replace(new RegExp("(?<!\\\\)\\b" + key + "\\b", "g"), "\\" + command)
      : result.replace(new RegExp("\\\\" + command + "\\b|" + symbol, "g"), key);
  }
  return result;
}
