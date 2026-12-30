import { repairCompactLatex } from "./latex-commands";

/**
 * Convert short LaTeX-annotated curriculum labels (e.g. `"条件概率 $P(A\\mid B)$"`)
 * into clean plain text for HTML `<input>`/`<textarea>` placeholders, `<option>`
 * labels, and search matching where KaTeX markup cannot render.
 */

export interface StripMathPlainTextOptions {
  /** Keep exponents/subscripts as plain ASCII (e.g. `^{18}O` -> `18O`) for substring search. */
  asciiScripts?: boolean;
}

const MATRIX_ENV_RE =
  /\\begin\{([a-zA-Z*]+)\}([\s\S]*?)\\end\{\1\}/g;

// A script group in either operand must not turn division into juxtaposition.
// TeX also accepts one token per operand, e.g. \dfrac13 or \tfrac{1}2.
const FRAC_RE =
  /\\[dtc]?frac(?![a-zA-Z])\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|([a-zA-Z0-9]))\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|([a-zA-Z0-9]))/g;
const BINOM_RE = /\\(?:t|d)?binom\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g;
const SQRT_N_RE = /\\sqrt\s*\[([^\]]*)\]\s*\{([^{}]*)\}/g;
const SQRT_RE = /\\sqrt\s*\{([^{}]*)\}/g;
const STACK_RE = /\\(?:overset|underset|stackrel)\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g;
const XARROW_RE = /\\xrightarrow(?:\[[^\]]*\])?\s*\{([^{}]*)\}/g;
const UNWRAP_CMD_RE =
  /\\(?:text|textrm|textbf|textit|textsf|texttt|textnormal|mathrm|mathbf|mathit|mathsf|mathcal|mathbb|mathfrak|mathscr|operatorname|ce|pu|vec|overrightarrow|overleftarrow|bar|overline|hat|widehat|tilde|widetilde|underline|boxed|boldsymbol|pmb)\s*\{([^{}]*)\}/g;

const STRUCTURAL_WRAPPER_RE =
  /^(?:frac|dfrac|tfrac|cfrac|binom|tbinom|dbinom|sqrt|overset|underset|stackrel|xrightarrow|text|textrm|textbf|textit|textsf|texttt|textnormal|mathrm|mathbf|mathit|mathsf|mathcal|mathbb|mathfrak|mathscr|operatorname|ce|pu|vec|overrightarrow|overleftarrow|bar|overline|hat|widehat|tilde|widetilde|underline|boxed|boldsymbol|pmb)$/;

const SYMBOL_MAP: Record<string, string> = {
  // Binary / relation / set / logic operators (spaced so `A\mid B` -> `A | B`)
  mid: " | ",
  nmid: " ∤ ",
  parallel: " ∥ ",
  perp: " ⊥ ",
  times: " × ",
  div: " ÷ ",
  le: " ≤ ",
  leq: " ≤ ",
  leqslant: " ≤ ",
  ge: " ≥ ",
  geq: " ≥ ",
  geqslant: " ≥ ",
  ne: " ≠ ",
  neq: " ≠ ",
  approx: " ≈ ",
  equiv: " ≡ ",
  cong: " ≅ ",
  simeq: " ≃ ",
  propto: " ∝ ",
  ll: " ≪ ",
  gg: " ≫ ",
  gtrless: " ≷ ",
  lesseqgtr: " ⋚ ",
  to: " → ",
  rightarrow: " → ",
  longrightarrow: " → ",
  mapsto: " ↦ ",
  leftarrow: " ← ",
  longleftarrow: " ← ",
  leftrightarrow: " ↔ ",
  longleftrightarrow: " ↔ ",
  Rightarrow: " ⇒ ",
  implies: " ⇒ ",
  Longrightarrow: " ⇒ ",
  Leftarrow: " ⇐ ",
  Longleftarrow: " ⇐ ",
  Leftrightarrow: " ⇔ ",
  iff: " ⇔ ",
  Longleftrightarrow: " ⇔ ",
  rightleftharpoons: " ⇌ ",
  in: " ∈ ",
  notin: " ∉ ",
  subset: " ⊂ ",
  subseteq: " ⊆ ",
  supset: " ⊃ ",
  supseteq: " ⊇ ",
  cup: " ∪ ",
  cap: " ∩ ",
  oplus: " ⊕ ",
  otimes: " ⊗ ",
  land: " ∧ ",
  lor: " ∨ ",

  // Compact symbols & operators
  cdot: "·",
  pm: "±",
  mp: "∓",
  sim: "~",
  uparrow: "↑",
  downarrow: "↓",
  infty: "∞",
  partial: "∂",
  nabla: "∇",
  sum: "∑",
  prod: "∏",
  int: "∫",
  iint: "∬",
  iiint: "∭",
  oint: "∮",
  forall: "∀",
  exists: "∃",
  nexists: "∄",
  neg: "¬",
  lnot: "¬",
  not: "¬",
  varnothing: "∅",
  emptyset: "∅",
  O: "O",
  triangle: "△",
  angle: "∠",
  square: "□",
  circ: "°",
  degree: "°",
  dots: "…",
  cdots: "…",
  ldots: "…",
  vdots: "⋮",
  ddots: "⋱",
  ell: "ℓ",
  prime: "′",
  langle: "⟨",
  rangle: "⟩",
  lfloor: "⌊",
  rfloor: "⌋",
  lceil: "⌈",
  rceil: "⌉",
  lbrace: "{",
  rbrace: "}",

  // Greek letters
  alpha: "α",
  beta: "β",
  gamma: "γ",
  delta: "δ",
  epsilon: "ε",
  varepsilon: "ε",
  zeta: "ζ",
  eta: "η",
  theta: "θ",
  vartheta: "ϑ",
  iota: "ι",
  kappa: "κ",
  lambda: "λ",
  mu: "μ",
  nu: "ν",
  xi: "ξ",
  pi: "π",
  rho: "ρ",
  sigma: "σ",
  tau: "τ",
  upsilon: "υ",
  phi: "φ",
  varphi: "φ",
  chi: "χ",
  psi: "ψ",
  omega: "ω",
  Gamma: "Γ",
  Delta: "Δ",
  Theta: "Θ",
  Lambda: "Λ",
  Xi: "Ξ",
  Pi: "Π",
  Sigma: "Σ",
  Upsilon: "Υ",
  Phi: "Φ",
  Psi: "Ψ",
  Omega: "Ω",
};

const NAMED_FUNCTIONS = new Set([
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
  "lg",
  "exp",
  "lim",
  "limsup",
  "liminf",
  "max",
  "min",
  "sup",
  "inf",
  "det",
  "dim",
  "ker",
  "gcd",
  "lcm",
  "arg",
  "deg",
  "mod",
]);

const SUPERSCRIPT_MAP: Record<string, string> = {
  "0": "⁰",
  "1": "¹",
  "2": "²",
  "3": "³",
  "4": "⁴",
  "5": "⁵",
  "6": "⁶",
  "7": "⁷",
  "8": "⁸",
  "9": "⁹",
  "+": "⁺",
  "-": "⁻",
  n: "ⁿ",
  i: "ⁱ",
};

function wrapFracOperand(part: string): string {
  const trimmed = part.trim();
  if (!trimmed) return "";
  if (trimmed.length > 1 && /[a-zA-Z0-9)\]}][+-]/.test(trimmed)) {
    return `(${trimmed})`;
  }
  return trimmed;
}

function toSuperscript(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  let out = "";
  for (const ch of trimmed) {
    const mapped = SUPERSCRIPT_MAP[ch];
    if (!mapped) return null;
    out += mapped;
  }
  return out;
}

export function stripMathDelimitersToPlainText(
  label: string,
  options?: StripMathPlainTextOptions,
): string {
  if (!label) return "";
  let out = repairCompactLatex(label);

  // Flatten matrix/cases environments cleanly before single-backslash stripping.
  out = out.replace(MATRIX_ENV_RE, (_m, env: string, body: string) => {
    const cleaned = body
      .replace(/\\\\/g, "; ")
      .replace(/&/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (/^(?:pmatrix|bmatrix|vmatrix|Bmatrix|matrix|cases)\*?$/.test(env)) {
      return `[${cleaned}]`;
    }
    return cleaned;
  });

  // Escaped dollar signs and LaTeX line breaks / spacing commands.
  out = out
    .replace(/\\\$/g, "$")
    .replace(/\\\\/g, "; ")
    .replace(/\\[,;:! ]/g, " ")
    .replace(/\\(?:q?quad|enspace|enskip|thinspace|medspace|thickspace)\b/g, " ");

  // Sizing modifiers and norm/abs bars.
  out = out
    .replace(
      /\\(?:left|right|middle|bigl|bigr|Bigl|Bigr|biggl|biggr|Biggl|Biggr|big|Big|bigg|Bigg)\s*\|\s*/g,
      " | ",
    )
    .replace(
      /\\(?:left|right|middle|bigl|bigr|Bigl|Bigr|biggl|biggr|Biggl|Biggr|big|Big|bigg|Bigg)\./g,
      "",
    )
    .replace(
      /\\(?:left|right|middle|bigl|bigr|Bigl|Bigr|biggl|biggr|Biggl|Biggr|big|Big|bigg|Bigg)\b/g,
      "",
    )
    .replace(/\\lvert\s*/g, "|")
    .replace(/\s*\\rvert\b/g, "|")
    .replace(/\\vert\b/g, "|")
    .replace(/\\lVert\s*/g, "‖")
    .replace(/\s*\\rVert\b/g, "‖")
    .replace(/\\Vert\b/g, "‖");

  // Compound `\not` relations and `\cdot` spacing before symbol lookups.
  out = out
    .replace(/\\not\s*\\implies\b/g, " ⇏ ")
    .replace(/\\not\s*\\in\b/g, " ∉ ")
    .replace(/\\not\s*\\equiv\b/g, " ≢ ")
    .replace(/\\not\s*=/g, " ≠ ")
    .replace(/\\cdot\s*/g, "·");

  // Replace symbol/function control sequences BEFORE unwrapping `\text{...}` so
  // boundaries like `\circ\text{C}` keep `\circ` separated from `C`.
  out = out.replace(/\\([a-zA-Z]+)(?![a-zA-Z])/g, (fullMatch, cmd: string, offset: number, full: string) => {
    if (STRUCTURAL_WRAPPER_RE.test(cmd)) {
      return fullMatch;
    }
    if (Object.hasOwn(SYMBOL_MAP, cmd)) {
      return SYMBOL_MAP[cmd];
    }
    const prev = offset > 0 ? full[offset - 1] : "";
    if (NAMED_FUNCTIONS.has(cmd)) {
      const next = full[offset + cmd.length + 1] ?? "";
      const left = /[\p{Script=Latin}\p{Number}\p{Script=Greek})\]}]/u.test(prev) ? " " : "";
      const right = next === "\\" || /[a-zA-Z0-9{]/.test(next) ? " " : "";
      return left + cmd + right;
    }
    return /[a-zA-Z0-9)]/.test(prev) ? ` ${cmd}` : cmd;
  });

  // Unwrap nested structured commands (up to 3 passes).
  for (let pass = 0; pass < 3; pass += 1) {
    const prev = out;
    out = out
      .replace(UNWRAP_CMD_RE, "$1")
      .replace(FRAC_RE, (_m, num, numToken, den, denToken) => {
        const left = wrapFracOperand(num ?? numToken);
        const right = wrapFracOperand(den ?? denToken);
        return `${left}/${right}`;
      })
      .replace(BINOM_RE, (_m, n: string, k: string) => `C(${n.trim()},${k.trim()})`)
      .replace(SQRT_N_RE, (_m, deg: string, body: string) => `${deg.trim()}√(${body.trim()})`)
      .replace(SQRT_RE, (_m, body: string) => `√(${body.trim()})`)
      .replace(STACK_RE, (_m, _top: string, base: string) => base)
      .replace(XARROW_RE, (_m, labelText: string) => {
        const clean = labelText.trim();
        return clean ? ` →(${clean}) ` : " → ";
      });
    if (out === prev) break;
  }

  // Strip any remaining bare wrapper names (without braces).
  out = out.replace(/\\([a-zA-Z]+)(?![a-zA-Z])/g, (_m, cmd: string) =>
    STRUCTURAL_WRAPPER_RE.test(cmd) ? "" : cmd,
  );

  // Degree marker (`0^\circ` -> `0^°` -> `0°`) and Unicode superscripts (`t^2`, `10^{-5}`).
  out = out.replace(/\^\{\s*°\s*\}|\^\s*°/g, "°");
  if (!options?.asciiScripts) {
    out = out
      .replace(/\^\{([^{}]+)\}/g, (match, inner: string) => toSuperscript(inner) ?? match)
      .replace(/\^([0-9+\-ni])(?![a-zA-Z0-9])/g, (match, ch: string) => toSuperscript(ch) ?? match);
  }

  // Strip remaining math delimiters and grouping braces/subscripts.
  return out
    .replace(/[$\\{}_^]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}
