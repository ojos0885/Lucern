import katex, { type KatexOptions } from "katex";
// Register \ce and \pu before the first KaTeX render, including server rendering.
import "katex/contrib/mhchem";
import spec from "../../shared/academic-latex-spec.json";

/**
 * Curated academic macro dictionary covering high-frequency arXiv CS/ML,
 * physics, and statistics shorthand that otherwise triggers KaTeX parse errors.
 *
 * Never mutate this object directly — KaTeX writes user `\def` / `\gdef` macros
 * into the `macros` option object it receives, so `createKatexOptions()` always
 * spreads a fresh shallow copy per render.
 */
export const KATEX_ACADEMIC_MACROS: Readonly<Record<string, string>> = Object.freeze({ ...spec.katex_macros });

function normalizeTextWithMiddleDots(tex: string): string {
  if (!tex.includes("\\text")) return tex;
  let out = "";
  let i = 0;
  while (i < tex.length) {
    const m = /^\\text\s*\{/.exec(tex.slice(i));
    if (!m) {
      out += tex[i];
      i += 1;
      continue;
    }
    const start = i;
    let j = i + m[0].length;
    let depth = 1;
    while (j < tex.length && depth > 0) {
      if (tex[j] === "\\") {
        j += 2;
        continue;
      }
      if (tex[j] === "{") depth += 1;
      else if (tex[j] === "}") depth -= 1;
      j += 1;
    }
    if (depth !== 0) {
      out += tex[i];
      i += 1;
      continue;
    }
    const body = tex.slice(i + m[0].length, j - 1);
    if (!/[\u00b7\u00b0]|\\cdot(?![A-Za-z])|\^\s*\\circ|\\Omega(?![A-Za-z])|\\equiv(?![A-Za-z])/.test(body)) {
      out += tex.slice(start, j);
      i = j;
      continue;
    }
    let inner = "";
    let d = 0;
    for (let k = 0; k < body.length; k += 1) {
      if (body[k] === "\\") {
        const rest = body.slice(k);
        const cdotMatch = /^\\cdot(?![A-Za-z])\s*/.exec(rest);
        if (d === 0 && cdotMatch) {
          inner += "}\\cdot\\text{";
          k += cdotMatch[0].length - 1;
          continue;
        }
        const omegaMatch = /^\\Omega(?![A-Za-z])/.exec(rest);
        if (d === 0 && omegaMatch) {
          inner += "}\\Omega\\text{";
          k += omegaMatch[0].length - 1;
          continue;
        }
        const equivMatch = /^\\equiv(?![A-Za-z])\s*/.exec(rest);
        if (d === 0 && equivMatch) {
          inner += "}{\\equiv}\\text{";
          k += equivMatch[0].length - 1;
          continue;
        }
        inner += body[k] + (body[k + 1] ?? "");
        k += 1;
        continue;
      }
      if (body[k] === "{") {
        d += 1;
        inner += "{";
        continue;
      }
      if (body[k] === "}") {
        d -= 1;
        inner += "}";
        continue;
      }
      if (d === 0 && body[k] === "\u00b7") {
        inner += "}\\cdot\\text{";
        continue;
      }
      if (d === 0 && body[k] === "\u00b0") {
        inner += "}{}^\\circ\\text{";
        continue;
      }
      if (d === 0 && body[k] === "^") {
        const circMatch = /^\^\s*\\circ\s*/.exec(body.slice(k));
        if (circMatch) {
          inner += "}{}^\\circ\\text{";
          k += circMatch[0].length - 1;
          continue;
        }
      }
      inner += body[k];
    }
    let rebuilt = `\\text{${inner}}`;
    rebuilt = rebuilt.replace(/\\text\{\}(?=[_^])/g, "{}");
    rebuilt = rebuilt.replace(/\\text\{\}/g, "");
    out += rebuilt;
    i = j;
  }
  return out;
}

const SPACE_PERCENT_CONTINUATION_RE =
  /^(?:[=<>+\-*/^_),;}\]|≈≤≥≠±×÷·&]|\\\\|\\(?:approx|sim|simeq|equiv|neq|le|leq|ge|geq|ll|gg|times|cdot|div|pm|mp|to|rightarrow|longrightarrow|Rightarrow|iff|in|notin|subset|cup|cap|frac|dfrac|tfrac|text|mathrm|left|right|quad|qquad|end|cr)(?![A-Za-z])|\\[,;:!])/;

/**
 * Escape unescaped literal `%` signs inside LaTeX math expressions so KaTeX
 * does not silently treat the rest of the line as a TeX comment (e.g.
 * `$P(D|+) = 16.42 % \approx 1/6$`, `$\text{灵敏度 99% 与概率%}$`, `$a \\% b$`).
 *
 * - Counts consecutive preceding backslashes (`\\` is a line break, so even
 *   counts mean `%` is unescaped; odd counts like `\%` stay idempotent).
 * - Always escapes unescaped `%` inside `\text{...}` / `\mbox{...}` (a comment
 *   there swallows the closing `}` and crashes KaTeX).
 * - Always escapes `%` directly attached to a non-whitespace token (`50%`,
 *   `50.%`, `[x]%`, `概率%`, `a\\%`).
 * - Preserves genuine TeX comments: multiline start-of-line `% ...` and
 *   space-preceded comments like `x=1 % \tag{2}` while still escaping
 *   space-preceded literal percentages at end-of-line or before math operators.
 */
export function escapeLiteralPercents(tex: string): string {
  if (!tex || !tex.includes("%")) return tex;
  const isMultiline = tex.includes("\n") || tex.includes("\r");
  let out = "";
  let lineStart = true;
  let inLineComment = false;
  let textArgDepth = 0;

  for (let i = 0; i < tex.length; i += 1) {
    const ch = tex[i];
    if (ch === "\n" || ch === "\r") {
      out += ch;
      lineStart = true;
      inLineComment = false;
      continue;
    }
    if (inLineComment) {
      out += ch;
      continue;
    }

    if (textArgDepth === 0 && ch === "\\") {
      const textOpen = /^\\(?:text|mbox)\s*\{/.exec(tex.slice(i));
      if (textOpen) {
        out += textOpen[0];
        i += textOpen[0].length - 1;
        textArgDepth = 1;
        lineStart = false;
        continue;
      }
    }

    if (textArgDepth > 0) {
      if (ch === "\\") {
        out += ch + (tex[i + 1] ?? "");
        i += 1;
        lineStart = false;
        continue;
      }
      if (ch === "{") {
        textArgDepth += 1;
        out += ch;
        lineStart = false;
        continue;
      }
      if (ch === "}") {
        textArgDepth -= 1;
        out += ch;
        lineStart = false;
        continue;
      }
      if (ch === "%") {
        out += "\\%";
        lineStart = false;
        continue;
      }
      out += ch;
      if (ch !== " " && ch !== "\t") lineStart = false;
      continue;
    }

    if (ch === "%") {
      let backslashes = 0;
      for (let j = i - 1; j >= 0 && tex[j] === "\\"; j -= 1) {
        backslashes += 1;
      }
      if (backslashes % 2 === 1) {
        out += "%";
      } else if (isMultiline && lineStart) {
        out += "%";
        inLineComment = true;
      } else {
        const prev = i > 0 ? tex[i - 1] : "";
        const attachedToToken = i > 0 && prev !== " " && prev !== "\t";
        if (attachedToToken || (i === 0 && !isMultiline)) {
          out += "\\%";
        } else {
          let lineEnd = tex.length;
          for (let k = i + 1; k < tex.length; k += 1) {
            if (tex[k] === "\n" || tex[k] === "\r") {
              lineEnd = k;
              break;
            }
          }
          const after = tex.slice(i + 1, lineEnd).trimStart();
          if (after === "" || SPACE_PERCENT_CONTINUATION_RE.test(after)) {
            out += "\\%";
          } else {
            out += "%";
            inLineComment = true;
          }
        }
      }
      lineStart = false;
      continue;
    }
    if (ch !== " " && ch !== "\t") {
      lineStart = false;
    }
    out += ch;
  }
  return out;
}

/**
 * Normalize legacy or outer LaTeX environments that KaTeX rejects into
 * semantically equivalent KaTeX-compatible environments, while keeping the
 * underlying source mathematically faithful.
 */
export function normalizeExtendedLatex(tex: string): string {
  if (!tex) return tex;
  let out = tex;
  const environments: Readonly<Record<string, string>> = spec.environments;
  // Compact MinerU OCR spaced environments (`\begin { aligned }` -> `\begin{aligned}`)
  // and map legacy environments (`eqnarray`, `flalign`, `multline`) via academic-latex-spec.
  out = out.replace(
    /\\(begin|end)\s*\{\s*([A-Za-z]+)(\*?)\s*\}/g,
    (_raw, bound: string, name: string, star: string) => {
      const mapped = Object.hasOwn(environments, name) ? environments[name] : `${name}${star}`;
      return `\\${bound}{${mapped}}`;
    },
  );
  // Compact MinerU OCR spaced scripts/braces/commands (`B _ { 1 }`, `\frac { 1 } { 3 }`, `\left \{`)
  out = out.replace(
    /\\(frac|dfrac|tfrac|sqrt|mathrm|mathbf|mathbb|mathcal|mathfrak|mathscr|boldsymbol|hat|tilde|bar|vec|overline|underline|text|operatorname)\s+\{/g,
    "\\$1{",
  );
  out = out.replace(/\\left\s*\\\{/g, "\\left\\{").replace(/\\right\s*\\\}/g, "\\right\\}");
  // Legacy text boxes -> \text (including MinerU spaced `\mbox {`)
  out = out.replace(/\\mbox\s*\{/g, "\\text{");
  // Normalize `[A-Za-z]\u0305` combining overline (e.g. `B̅` -> `\overline{B}`)
  out = out.replace(/([A-Za-z])\u0305/g, "\\overline{$1}");
  // Normalize bare `\sqrt[n]` missing a body argument (e.g. `\sqrt[3]` -> `\sqrt[3]{\cdot}`)
  out = out.replace(/\\sqrt\[(\d+)\](?!\s*(?:[{[\u005c]|[A-Za-z0-9]))/g, "\\sqrt[$1]{\\cdot}");
  // Normalize `\text{ \Omega}` / `\text{k\Omega}` -> `\,\Omega` / `\,\text{k}\Omega`
  out = out.replace(/\\text\{\s*\\Omega\s*\}/g, "\\,\\Omega");
  out = out.replace(/\\text\{\s*([A-Za-z]+)\\Omega\s*\}/g, "\\,\\text{$1}\\Omega");
  // Normalize unbraced `_\max` / `_\min` / `^\max` / `^\min`
  out = out.replace(/([_^])\\(max|min)\b/g, "$1{\\$2}");
  // Normalize `\text{...}` containing Unicode `·`, `°`, `\cdot`, `^\circ`, or `\Omega`
  out = normalizeTextWithMiddleDots(out);
  // Non-essential LaTeX numbering suppressors & labels that KaTeX rejects
  out = out.replace(/\\label\*?\{[^{}]{1,120}\}/g, "");
  out = out.replace(/\\(?:nonumber|notag)\b/g, "");
  // Escape literal percentage signs inside math (including space/CJK/punctuation-preceded
  // and post-linebreak `\\%` cases) while preserving multiline start-of-line TeX comments.
  out = escapeLiteralPercents(out);
  return out;
}

/**
 * Build a fresh, hardened KaTeX options object (safe `trust: false`,
 * `mhchem` active on the katex singleton, and fresh academic macros copy).
 */
export function createKatexOptions(overrides?: KatexOptions): KatexOptions {
  return {
    throwOnError: false,
    strict: "ignore",
    trust: false,
    maxExpand: 1000,
    maxSize: 20,
    ...overrides,
    macros: {
      ...KATEX_ACADEMIC_MACROS,
      ...(overrides?.macros ?? {}),
    },
  };
}

const CHEM_PROTECTED_RE =
  /\\(?:ce|pu|text|mathrm|operatorname|mathbf)\s*\{(?:[^{}]|\{[^{}]*\})*\}/g;
const CHEM_UNIT_RE =
  /\b(g|kg|mg|mol|mmol|L|mL|kJ|J|Pa|kPa|atm|bar)\s*\/\s*(mol|L|mL|s|min|K|g)\b/g;
const CHEM_CONST_RE = /\b(N_A|V_m|K_w|K_a|K_b|K_\{sp\}|pOH|pH)\b/g;
const CHEM_MULTI_FORMULA_RE =
  /(?<![A-Za-z\\])(\d*\s*(?:H_?2SO_?4|HNO_?3|CH_?3COOH|C_?2H_?5OH|Na_?2CO_?3|NaHCO_?3|CaCO_?3|Na_?2O_?2|BaSO_?4|KMnO_?4|FeCl_?[23]|CuCl_?2|MnO_?4\^\{?-\}?|Cr_?2O_?7\^\{?2-\}?|SO_?4\^\{?2-\}?|NH_?4\^\{?\+?\}?|NO_?3\^\{?-\}?|Fe\^\{?[23]\+\}?|Cu\^\{?2\+\}?|OH\^\{?-\}?|H\^\{?\+\}?|Cl\^\{?-\}?|Na\^\{?\+?\}?|H_?2O|CO_?2|SO_?[23]|NH_?3|NaOH|NaCl|AgCl|HCl|CH_?4))(?![A-Za-z0-9])/g;
const CHEM_DIATOMIC_RE = /(?<![A-Za-z\\])(\d*\s*(?:H_?2|O_?2|N_?2|Cl_?2|Br_?2|I_?2|F_?2))(?![A-Za-z0-9])/g;

function maskProtectedLatex(
  input: string,
): { masked: string; restore: (s: string) => string } {
  const slots: string[] = [];
  const masked = input.replace(CHEM_PROTECTED_RE, (m) => {
    const idx = slots.push(m) - 1;
    return `\uE000${idx}\uE001`;
  });
  return {
    masked,
    restore: (s: string) => s.replace(/\uE000(\d+)\uE001/g, (_, idx) => slots[Number(idx)] ?? ""),
  };
}

function cleanCeFormula(raw: string): string {
  return raw.replace(/_/g, "").replace(/\^\{([^}]+)\}/g, "^$1").trim();
}

/**
 * Normalize upright chemistry formulas, ions, equilibrium constants, and SI ratio units
 * inside a LaTeX math expression (without wrapping already-protected `\ce`/`\mathrm`/`\text` spans).
 */
export function normalizeChemLatexInMath(tex: string, forceChem = false): string {
  if (!tex) return tex;
  const { masked, restore } = maskProtectedLatex(tex);
  let out = masked;
  const hasReactionContext =
    forceChem ||
    /(?:->|\\rightarrow|\\longrightarrow|\\rightleftharpoons)/.test(out) ||
    CHEM_MULTI_FORMULA_RE.test(out);
  CHEM_MULTI_FORMULA_RE.lastIndex = 0;

  out = out.replace(CHEM_UNIT_RE, "\\mathrm{$1/$2}");
  out = out.replace(CHEM_CONST_RE, "\\mathrm{$1}");
  out = out.replace(CHEM_MULTI_FORMULA_RE, (_m, formula: string) => `\\ce{${cleanCeFormula(formula)}}`);
  if (hasReactionContext) {
    out = out.replace(CHEM_DIATOMIC_RE, (_m, formula: string) => `\\ce{${cleanCeFormula(formula)}}`);
  }
  return restore(out);
}

const PROSE_MATH_SPLIT_RE =
  /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\\\n])+?(?<!\s)\$)/g;

/**
 * Normalize bare chemistry reactions/formulas/units and common raw ASCII math tokens
 * in mixed prose + inline math strings so they render cleanly via `InlineMathText`.
 */
export function normalizeChemProseAndMath(text: string, forceChem = false): string {
  if (!text) return text;
  const parts = text.split(PROSE_MATH_SPLIT_RE);
  return parts
    .map((part, idx) => {
      if (!part) return "";
      if (idx % 2 === 1) {
        if (part.startsWith("$$") && part.endsWith("$$")) {
          return `$$${normalizeChemLatexInMath(part.slice(2, -2), forceChem)}$$`;
        }
        if (part.startsWith("$") && part.endsWith("$")) {
          return `$${normalizeChemLatexInMath(part.slice(1, -1), forceChem)}$`;
        }
        if (part.startsWith("\\(") && part.endsWith("\\)")) {
          return `\\(${normalizeChemLatexInMath(part.slice(2, -2), forceChem)}\\)`;
        }
        if (part.startsWith("\\[") && part.endsWith("\\]")) {
          return `\\[${normalizeChemLatexInMath(part.slice(2, -2), forceChem)}\\]`;
        }
        return part;
      }

      let out = part;
      // Bare reaction strings such as "2FeCl3 + Cu" or "2FeCl3 + Cu -> 2FeCl2 + CuCl2"
      out = out.replace(
        /(?<![A-Za-z$\\])(\d*\s*[A-Z][A-Za-z0-9]*(?:\s*\+\s*\d*\s*[A-Z][A-Za-z0-9]*)+(?:\s*(?:->|→|\\rightarrow)\s*\d*\s*[A-Z][A-Za-z0-9]*(?:\s*\+\s*\d*\s*[A-Z][A-Za-z0-9]*)*)?)/g,
        (match) => {
          if (/(?:Fe|Cu|Cl|Na|Ca|Mg|Al|Zn|Ag|Ba|Mn|Cr|H_?2|O_?2|N_?2|SO|NH|NO|OH|CO_?2|H_?2O)/.test(match)) {
            return `$\\ce{${match.replace(/→/g, "->").replace(/_/g, "")}}$`;
          }
          return match;
        },
      );
      // Protect newly created $...$ spans before running formula/unit passes
      const subParts = out.split(PROSE_MATH_SPLIT_RE);
      return subParts
        .map((sub, subIdx) => {
          if (!sub || subIdx % 2 === 1) return sub;
          let prose = sub;
          prose = prose.replace(CHEM_MULTI_FORMULA_RE, (_m, f: string) => `$\\ce{${cleanCeFormula(f)}}$`);
          if (forceChem) {
            prose = prose.replace(CHEM_DIATOMIC_RE, (_m, f: string) => `$\\ce{${cleanCeFormula(f)}}$`);
          }
          prose = prose.replace(CHEM_UNIT_RE, "$\\mathrm{$1/$2}$");
          prose = prose.replace(CHEM_CONST_RE, "$\\mathrm{$1}$");
          prose = prose.replace(/√\(([^()\n]{1,40})\)/g, (_m, inner: string) => `$\\sqrt{${inner.trim()}}$`);
          prose = prose.replace(
            /∑\s*1\s*\/\s*\[([^\]]+)\]/g,
            (_m, denom: string) => `$\\sum \\frac{1}{${denom.trim()}}$`,
          );
          prose = prose.replace(
            /(?<![A-Za-z0-9$\\])([A-Za-z])\s*=\s*([A-Za-z])\s*[·•]\s*Δ([A-Za-z])(?![A-Za-z0-9])/g,
            (_m, lhs: string, rhs1: string, rhs2: string) => `$${lhs} = ${rhs1} \\cdot \\Delta ${rhs2}$`,
          );
          return prose;
        })
        .join("");
    })
    .join("");
}

export interface SvgMathSegment {
  text: string;
  kind: "normal" | "sub" | "sup";
}

const CHEM_ELEMENTS = new Set([
  "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
  "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
  "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
  "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
  "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
  "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
  "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
  "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
  "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
  "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
  "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
  "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
]);

const RECOGNIZED_DIATOMICS = new Set([
  "H2", "N2", "O2", "O3", "F2", "Cl2", "Br2", "I2",
]);

function pushSvgSegment(out: SvgMathSegment[], text: string, kind: "normal" | "sub" | "sup"): void {
  if (!text) return;
  const last = out[out.length - 1];
  if (kind === "normal" && last && last.kind === "normal") {
    last.text += text;
    return;
  }
  out.push({ text, kind });
}

function tryMatchChemicalFormula(
  str: string,
  start: number,
): { end: number; segments: SvgMathSegment[] } | null {
  if (start > 0 && /[A-Za-z0-9]/.test(str[start - 1])) return null;
  let pos = start;
  const segments: SvgMathSegment[] = [];

  // Optional stoichiometric coefficient digits immediately preceding an uppercase element
  const coeffMatch = /^\d+/.exec(str.slice(pos));
  let coeffLen = 0;
  if (coeffMatch) {
    const afterCoeff = str[pos + coeffMatch[0].length];
    if (!afterCoeff || !/[A-Z]/.test(afterCoeff)) return null;
    coeffLen = coeffMatch[0].length;
    pushSvgSegment(segments, coeffMatch[0], "normal");
    pos += coeffLen;
  }

  let elementCount = 0;
  let hasSubDigits = false;
  const bodyStart = pos;

  const parseUnits = (stopOnCloseParen: boolean): boolean => {
    let parsedAny = false;
    while (pos < str.length) {
      const ch = str[pos];
      if (stopOnCloseParen && ch === ")") return parsedAny;
      if (ch === "(") {
        pos += 1;
        pushSvgSegment(segments, "(", "normal");
        if (!parseUnits(true) || str[pos] !== ")") return false;
        pos += 1;
        pushSvgSegment(segments, ")", "normal");
        const grpDigits = /^\d+/.exec(str.slice(pos));
        if (grpDigits) {
          pushSvgSegment(segments, grpDigits[0], "sub");
          pos += grpDigits[0].length;
          hasSubDigits = true;
        }
        parsedAny = true;
        continue;
      }
      const elemMatch = /^([A-Z][a-z]?)/.exec(str.slice(pos));
      if (!elemMatch) break;
      const sym = elemMatch[1];
      if (!CHEM_ELEMENTS.has(sym)) return false;
      pos += sym.length;
      // Reject lowercase continuation not forming a valid element (e.g. "Base64", "OAuth2")
      if (pos < str.length && /[a-z]/.test(str[pos])) return false;
      elementCount += 1;
      pushSvgSegment(segments, sym, "normal");
      const digits = /^\d+/.exec(str.slice(pos));
      if (digits) {
        pushSvgSegment(segments, digits[0], "sub");
        pos += digits[0].length;
        hasSubDigits = true;
      }
      parsedAny = true;
    }
    return parsedAny;
  };

  if (!parseUnits(false)) return null;
  const formulaCore = str.slice(bodyStart, pos);

  // Optional ion charge: `^{2-}`, `^2-`, `^+`, or trailing `+`/`-` right after a digit
  let hasCharge = false;
  if (pos < str.length) {
    const bracedCharge = /^\^\{([+-]?\d*[+-]?)\}/.exec(str.slice(pos));
    const bareCaretCharge = /^\^([+-]?\d*[+-]?)/.exec(str.slice(pos));
    if (bracedCharge && bracedCharge[1]) {
      pushSvgSegment(segments, bracedCharge[1], "sup");
      pos += bracedCharge[0].length;
      hasCharge = true;
    } else if (bareCaretCharge && bareCaretCharge[1]) {
      pushSvgSegment(segments, bareCaretCharge[1], "sup");
      pos += bareCaretCharge[0].length;
      hasCharge = true;
    } else if (
      hasSubDigits &&
      (str[pos] === "+" || str[pos] === "-") &&
      (pos + 1 >= str.length || !/[A-Za-z0-9]/.test(str[pos + 1]))
    ) {
      pushSvgSegment(segments, str[pos], "sup");
      pos += 1;
      hasCharge = true;
    }
  }

  // Must end at a clean non-alphanumeric boundary (and not `D1-001` style id)
  if (pos < str.length && /[A-Za-z0-9]/.test(str[pos])) return null;
  if (pos < str.length && str[pos] === "-" && /\d/.test(str[pos + 1] ?? "")) return null;
  if (!hasSubDigits && !hasCharge) return null;

  const isMultiElementFormula = elementCount >= 2 && hasSubDigits;
  const isRecognizedDiatomic = elementCount === 1 && RECOGNIZED_DIATOMICS.has(formulaCore);
  if (!isMultiElementFormula && !isRecognizedDiatomic) return null;

  return { end: pos, segments };
}

const SVG_MATH_SIMPLE_TOKEN_RE =
  /^_\{([^}]+)\}|^_([A-Za-z0-9+\-]+)|^\^\{([^}]+)\}|^\^([A-Za-z0-9+\-]+)|^([A-Za-z])(\d{1,2})(?![A-Za-z0-9]|-\d)/;

/**
 * Split SVG label strings containing `x_0`, `f_max`, `x^2`, `Q1..Q4`, `e1..e2`,
 * and chemical formulas (`2FeCl3`, `CuCl2`, `H2O`, `CO2`, `H2SO4`, `SO4^2-`, `Na2O2`, `Fe(OH)3`)
 * into structured normal/subscript/superscript segments for `<tspan dy>` rendering.
 */
export function parseSvgMathSegments(raw: string): SvgMathSegment[] {
  const cleaned = (raw || "").replace(/^\$(.*)\$$/, "$1");
  if (!cleaned) return [{ text: "", kind: "normal" }];
  const out: SvgMathSegment[] = [];
  let i = 0;

  while (i < cleaned.length) {
    const chem = tryMatchChemicalFormula(cleaned, i);
    if (chem) {
      for (const seg of chem.segments) {
        pushSvgSegment(out, seg.text, seg.kind);
      }
      i = chem.end;
      continue;
    }

    const canMatchIsolatedAlphaNum = i === 0 || !/[A-Za-z0-9]/.test(cleaned[i - 1]);
    const rest = cleaned.slice(i);
    const m = SVG_MATH_SIMPLE_TOKEN_RE.exec(rest);
    if (m) {
      if (m[1] !== undefined || m[2] !== undefined) {
        pushSvgSegment(out, m[1] ?? m[2] ?? "", "sub");
        i += m[0].length;
        continue;
      }
      if (m[3] !== undefined || m[4] !== undefined) {
        pushSvgSegment(out, m[3] ?? m[4] ?? "", "sup");
        i += m[0].length;
        continue;
      }
      if (m[5] !== undefined && m[6] !== undefined && canMatchIsolatedAlphaNum) {
        pushSvgSegment(out, m[5], "normal");
        pushSvgSegment(out, m[6], "sub");
        i += m[0].length;
        continue;
      }
    }

    pushSvgSegment(out, cleaned[i], "normal");
    i += 1;
  }

  return out.length > 0 ? out : [{ text: cleaned, kind: "normal" }];
}

export { katex };
