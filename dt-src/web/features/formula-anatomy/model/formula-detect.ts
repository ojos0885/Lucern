export interface FormulaSpanLike {
  start: number;
  end: number;
}

export interface FormulaHighlightPalette {
  border: string;
  bg: string;
  ink: string;
}

export function normalizeClientLatex(raw: string): string {
  let s = (raw || "").trim();
  if (!s) return "";
  const pairs: ReadonlyArray<[string, string]> = [
    ["$$", "$$"],
    ["\\[", "\\]"],
    ["\\(", "\\)"],
    ["$", "$"],
  ];
  for (const [left, right] of pairs) {
    if (s.startsWith(left) && s.endsWith(right) && s.length > left.length + right.length) {
      s = s.slice(left.length, -right.length).trim();
    }
  }
  return s
    .replace(/\r\n/g, "\n")
    .replace(/[ \t]+/g, " ")
    .trim();
}

const DISPLAY_MATH_RE = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/;
const INLINE_MATH_RE = /\\\(([\s\S]+?)\\\)|(?<!\\)\$(?!\s)((?:\\.|[^$\n])+?)(?<!\s)\$/;
const LATEX_CMD_SIGNAL_RE =
  /\\(?:frac|dfrac|tfrac|int|oint|sum|prod|lim|nabla|partial|sqrt|sin|cos|tan|exp|ln|log|alpha|beta|gamma|delta|epsilon|varepsilon|theta|lambda|mu|pi|rho|sigma|tau|phi|omega|Delta|Sigma|Phi|Omega|mathbf|mathbb|vec|det|cdot|times|leq|geq|neq|approx|equiv|infty)\b/;
const UNICODE_MATH_SIGNAL_RE = /[∫∑∏∇∂√±×÷≈≠≤≥∞α-ωΑ-Ω²³]/;
const URL_OR_HTML_ATTR_RE =
  /(?:https?:\/\/|www\.|\b(?:class|href|src|style|id|data-[a-z-]+)\s*=\s*["'])/i;
const EQUATION_STRUCTURE_RE =
  /(?<![A-Za-z0-9/?&_-])[A-Za-zα-ωΑ-Ω][A-Za-z0-9_()|,\s']{0,24}=\s*[^=\n"'&]{1,120}/;
const BIG_DISPLAY_OPERATOR_RE = /^\\(?:oint|iint|iiint|int|sum|prod|lim|frac|dfrac)(?![A-Za-z])/;

/**
 * Detect whether a selected PDF quote/annotation or OCR text contains a mathematical
 * formula and return the cleanest LaTeX slice (or `null` for plain prose).
 */
export function extractFormulaFromSelection(raw: string): string | null {
  const text = (raw || "").trim();
  if (!text) return null;

  const displayMatch = DISPLAY_MATH_RE.exec(text);
  if (displayMatch) {
    const inner = normalizeClientLatex(displayMatch[1] || displayMatch[2] || "");
    if (inner.length >= 2) return inner;
  }

  const inlineMatch = INLINE_MATH_RE.exec(text);
  if (inlineMatch) {
    const inner = normalizeClientLatex(inlineMatch[1] || inlineMatch[2] || "");
    if (inner.length >= 2) return inner;
  }

  if (LATEX_CMD_SIGNAL_RE.test(text)) {
    const cleaned = normalizeClientLatex(text);
    if (cleaned.length >= 2 && cleaned.length <= 600) return cleaned;
  }

  // Plain/Unicode textbook formulas like `P(B | A) = P(AB) / P(A)`, `F = ma`, `公式 2.3：F = ma`, `∇f = 0`, `σ² = E[(X-μ)²]`
  if (URL_OR_HTML_ATTR_RE.test(text)) {
    return null;
  }
  const cjkCount = (text.match(/[\u4e00-\u9fff]/g) ?? []).length;
  if (cjkCount <= 16 && text.length <= 220) {
    const colonParts = text.split(/[：:]/);
    const candidate =
      cjkCount > 6 && colonParts.length > 1 ? colonParts[colonParts.length - 1].trim() : text;
    const candCjk = (candidate.match(/[\u4e00-\u9fff]/g) ?? []).length;
    if (candCjk <= 6 && candidate.length >= 2) {
      if (UNICODE_MATH_SIGNAL_RE.test(candidate)) {
        return candidate;
      }
      if (EQUATION_STRUCTURE_RE.test(candidate)) {
        const m = EQUATION_STRUCTURE_RE.exec(candidate);
        if (m && m[0].trim().length >= 3) {
          return m[0].trim();
        }
      }
    }
  }
  return null;
}

/**
 * Extract the primary display or prominent formula inside a whiteboard `board_markdown` block.
 */
export function extractPrimaryDisplayFormula(markdown: string): string | null {
  const text = (markdown || "").trim();
  if (!text) return null;
  const displayMatch = DISPLAY_MATH_RE.exec(text);
  if (displayMatch) {
    const inner = normalizeClientLatex(displayMatch[1] || displayMatch[2] || "");
    if (inner.length >= 2) return inner;
  }
  // Check standalone formula line wrapped in `$...$`
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (
      line.startsWith("$") &&
      line.endsWith("$") &&
      !line.startsWith("$$") &&
      line.length >= 5 &&
      line.indexOf("$", 1) === line.length - 1
    ) {
      const inner = normalizeClientLatex(line);
      if (inner.length >= 3 && /[=<>]|\\[a-zA-Z]+/.test(inner)) {
        return inner;
      }
    }
  }
  return null;
}

function hasBalancedBraces(fragment: string): boolean {
  let depth = 0;
  for (let i = 0; i < fragment.length; i += 1) {
    const ch = fragment[i];
    if (ch === "\\") {
      i += 1;
      continue;
    }
    if (ch === "{") depth += 1;
    else if (ch === "}") {
      depth -= 1;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

/**
 * Wrap exact non-overlapping token spans inside `normalizedLatex` using KaTeX-safe
 * (`trust: false`) `\\fcolorbox` highlights so clicking any token lights up the
 * corresponding fragments in the hero equation.
 */
export function buildHighlightedHeroLatex(
  normalizedLatex: string,
  spans: ReadonlyArray<FormulaSpanLike>,
  palette: FormulaHighlightPalette,
): string {
  if (!normalizedLatex || !spans.length) return normalizedLatex;
  const valid = spans
    .filter(
      (s) =>
        Number.isInteger(s.start) &&
        Number.isInteger(s.end) &&
        s.start >= 0 &&
        s.end > s.start &&
        s.end <= normalizedLatex.length,
    )
    .sort((a, b) => a.start - b.start);

  if (!valid.length) return normalizedLatex;

  // Deduplicate overlapping spans defensively
  const clean: FormulaSpanLike[] = [];
  for (const span of valid) {
    const prev = clean[clean.length - 1];
    if (prev && span.start < prev.end) continue;
    clean.push(span);
  }

  let out = normalizedLatex;
  for (let i = clean.length - 1; i >= 0; i -= 1) {
    const { start, end } = clean[i];
    const frag = out.slice(start, end);
    if (!frag.trim() || !hasBalancedBraces(frag)) continue;
    const isBigOp = BIG_DISPLAY_OPERATOR_RE.test(frag.trim());
    // Use KaTeX-native \mathchoice (safe under trust: false) so symbols in
    // display/text slots get a crisp \fcolorbox while superscript/subscript slots
    // stay proportional (\scriptstyle / \scriptscriptstyle) without colliding
    // with fraction bars or adjacent exponents (e.g. e^{-\frac{(x-\mu)^2}{2\sigma^2}}).
    const wrapped = isBigOp
      ? `{\\fcolorbox{${palette.border}}{${palette.bg}}{$\\textcolor{${palette.ink}}{\\displaystyle ${frag}}$}}`
      : `{\\mathchoice{\\fcolorbox{${palette.border}}{${palette.bg}}{$\\displaystyle\\textcolor{${palette.ink}}{${frag}}$}}{\\fcolorbox{${palette.border}}{${palette.bg}}{$\\textstyle\\textcolor{${palette.ink}}{${frag}}$}}{\\colorbox{${palette.bg}}{$\\scriptstyle\\textcolor{${palette.ink}}{${frag}}$}}{\\colorbox{${palette.bg}}{$\\scriptscriptstyle\\textcolor{${palette.ink}}{${frag}}$}}}`;
    out = out.slice(0, start) + wrapped + out.slice(end);
  }
  return out;
}

/** Compare notation, never mathematical equivalence. Preserve case, numbers and
 * TeX command boundaries. The two tokens in 2 0 must not silently become 20. */
const STEP_NOTATION = new Map([
  ["−", "-"],
  ["\\times", "×"],
  ["\\cdot", "·"],
  ["\\le", "≤"],
  ["\\leq", "≤"],
  ["<=", "≤"],
  ["\\ge", "≥"],
  ["\\geq", "≥"],
  [">=", "≥"],
  ["\\ne", "≠"],
  ["\\neq", "≠"],
  ["!=", "≠"],
  ["\\dfrac", "\\frac"],
  ["\\tfrac", "\\frac"],
]);
const STEP_LAYOUT = /^\\(?:left|right|displaystyle|quad|qquad|[,;:! ])$/;

export function normalizeStepAttempt(raw: string): string {
  const tokens = normalizeClientLatex(raw).match(
    /\\[A-Za-z]+|\\.|(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)|[<>!]=|[^\s]/gu,
  );
  return (tokens ?? [])
    .filter((token) => !STEP_LAYOUT.test(token))
    .map((token) => STEP_NOTATION.get(token) ?? token)
    .join(" ");
}

export function matchesWrittenStep(input: string, reference: string): boolean {
  const attempt = normalizeStepAttempt(input);
  const target = normalizeStepAttempt(reference);
  if (!attempt || !target) return false;
  if (attempt === target) return true;

  // A named quantity may introduce a chain, as in L = b - c = 0.
  // A complete final equality counts. A fragment of a subscript does not.
  const terms = target.split(" = ");
  if (terms.length < 3 || terms.some((term) => !term || /[<>≤≥≠]/.test(term))) return false;
  if (attempt !== terms.slice(-2).join(" = ")) return false;
  return terms.every((term) => {
    let depth = 0;
    for (const token of term.split(" ")) {
      if ("([{".includes(token)) depth++;
      if (")]}".includes(token) && --depth < 0) return false;
    }
    return depth === 0;
  });
}
