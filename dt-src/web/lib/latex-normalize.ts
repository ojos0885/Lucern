/**
 * Turn the maths an LLM actually writes into the maths remark-math can parse.
 *
 * Nothing in the product tells a model which delimiters to use, so one answer
 * arrives as `$x$`, the next as `\(x\)`, the next with the formula in a code
 * span, and the next with no delimiters at all. remark-math only understands
 * `$...$` and `$$...$$`, so everything else reached the reader as raw source —
 * "the LaTeX didn't render". At the same time remark-math's `$` rule is loose
 * enough to swallow prose ("$5 and $10" renders as one formula, both dollar
 * signs gone), which is the same bug seen from the other side — "the $$ got
 * eaten".
 *
 * This module is the single place that reconciles the two. It runs before the
 * markdown parser and leaves behind only `$...$` / `$$...$$` spans remark-math
 * will read the way the writer meant, with every other `$` escaped so it stays
 * a dollar sign.
 *
 * Everything here is deliberately conservative: code blocks and code spans are
 * masked before any rewrite, a bare fragment is only wrapped when every
 * backslash token in it is a control sequence KaTeX knows, and an ambiguous
 * `$` is left as text rather than guessed into a formula.
 */

import { isKnownLatexCommand, isMathTriggerCommand } from "./latex-commands";

const FENCE_LINE_RE = /^ {0,3}(`{3,}|~{3,})(.*)$/;
const INLINE_CODE_SPAN_RE = /(`+)([^`\n]+?)\1/g;
// `$$...$$` first so a display span is never split into two inline ones.
const MATH_SPAN_RE = /\$\$[\s\S]*?\$\$|\$(?!\s)(?:\\.|[^$\n])*?(?<!\s)\$/g;
const CJK_RE =
  /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]|[，。、；：？！（）《》「」【】…—]/u;
const LATEX_STRUCTURE_RE = /\\[a-zA-Z]+|[\^_]|\\\\/;
// Function names a writer may legitimately spell out inside a formula.
const MATH_WORDS = new Set([
  "sin",
  "cos",
  "tan",
  "cot",
  "sec",
  "csc",
  "log",
  "ln",
  "exp",
  "lim",
  "max",
  "min",
  "sup",
  "inf",
  "det",
  "dim",
  "gcd",
  "lcm",
  "mod",
  "arg",
  "sqrt",
  "abs",
]);

// ---------------------------------------------------------------------------
// masking
// ---------------------------------------------------------------------------

// A printable sentinel rather than a control character: masked text passes
// through regexes, `split`/`join` and (during debugging) the console, and a
// stray placeholder is legible in the output instead of invisible.
const MASK_PREFIX = "@@DTMASK";
const MASK_SUFFIX = "@@";

type Mask = {
  masked: string;
  restore: (value: string) => string;
};

function maskSpans(content: string, regex: RegExp, label: string): Mask {
  const spans: string[] = [];
  const masked = content.replace(regex, (match) => {
    spans.push(match);
    return `${MASK_PREFIX}${label}${spans.length - 1}${MASK_SUFFIX}`;
  });
  const placeholder = new RegExp(
    `${MASK_PREFIX}${label}(\\d+)${MASK_SUFFIX}`,
    "g",
  );
  return {
    masked,
    restore: (value: string) =>
      value.replace(placeholder, (_m, idx: string) => spans[Number(idx)] ?? ""),
  };
}

/**
 * Run a transform over the prose of a markdown document, leaving every fenced
 * code block byte-for-byte intact.
 *
 * Without this a tutorial *about* LaTeX had its own examples rewritten — a
 * ```tex fence containing a `\(x+y\)` sample came out as ` $x+y$ `.
 */
export function mapMarkdownProse(
  content: string,
  transform: (text: string) => string,
): string {
  if (!content.includes("```") && !content.includes("~~~")) {
    return transform(content);
  }

  const lines = content.split("\n");
  const out: string[] = [];
  let prose: string[] = [];
  let fence: string | null = null;

  const flush = () => {
    if (prose.length === 0) return;
    out.push(transform(prose.join("\n")));
    prose = [];
  };

  for (const line of lines) {
    const match = FENCE_LINE_RE.exec(line);
    const marker = match?.[1];

    if (fence) {
      out.push(line);
      // A closing fence carries no info string; a same-char line with one
      // (```tex inside a ```text block) is code content, not a close.
      if (
        marker &&
        marker[0] === fence[0] &&
        marker.length >= fence.length &&
        (match?.[2] ?? "").trim() === ""
      ) {
        fence = null;
      }
      continue;
    }

    if (marker) {
      flush();
      out.push(line);
      fence = marker;
      continue;
    }

    prose.push(line);
  }

  flush();
  return out.join("\n");
}

// ---------------------------------------------------------------------------
// is this maths?
// ---------------------------------------------------------------------------

/** Every `\word` in the fragment is a control sequence KaTeX understands. */
function commandsAreKnown(fragment: string): boolean {
  for (const match of fragment.matchAll(/\\([a-zA-Z]+)/g)) {
    if (!isKnownLatexCommand(match[1])) return false;
  }
  return true;
}

function hasTriggerCommand(fragment: string): boolean {
  for (const match of fragment.matchAll(/\\([a-zA-Z]+)/g)) {
    if (isMathTriggerCommand(match[1])) return true;
  }
  return false;
}

function bracesBalanced(fragment: string): boolean {
  let depth = 0;
  for (let i = 0; i < fragment.length; i += 1) {
    if (fragment[i] === "\\") {
      i += 1;
      continue;
    }
    if (fragment[i] === "{") depth += 1;
    else if (fragment[i] === "}") {
      depth -= 1;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

/**
 * Would this body, if it were between delimiters, be a formula rather than
 * prose that happens to sit between two dollar signs?
 *
 * `tight` is remark-math's own shape test (no space just inside the
 * delimiters). A loose body has to work harder to be believed, because a loose
 * `$` is overwhelmingly currency.
 */
const WINDOWS_PATH_RE = /(?:^|[\s(])[A-Za-z]:\\|\\(?:Users|Windows|Program\s+Files|AppData)\\/i;

function plausibleMathBody(body: string, tight: boolean): boolean {
  const value = body.trim();
  if (!value || value.includes("\n\n")) return false;
  if (value.includes(MASK_PREFIX)) return false;

  // Real LaTeX structure settles it: allow extended academic/MathJax commands
  // (e.g. `\mqty`, `\mathbbm`, `\cancelto`, `\intertext`) up to 2400 chars so
  // Layer 4 MathJax rescue can render them instead of escaping `$` to `\$`,
  // while still rejecting obvious Windows filesystem paths.
  if (LATEX_STRUCTURE_RE.test(value)) {
    if (value.length > 2400) return false;
    if (WINDOWS_PATH_RE.test(value)) return false;
    if (commandsAreKnown(value)) return true;
    // Allow extended/unknown TeX commands when the expression has clear TeX syntax
    // (braced/delimited command args `\cmd{...}` / `\mqty(...)`, environments, `&`/`\\`, or math operators/scripts).
    return (
      bracesBalanced(value) &&
      (/\\[a-zA-Z]+\s*[({[]/.test(value) ||
        /\\begin\s*\{/.test(value) ||
        /[=^_<>+\-*/&]|\\\\/.test(value))
    );
  }

  if (value.length > 60) return false;

  if (CJK_RE.test(value)) {
    // "速度 = 路程/时间" is a formula a Chinese tutor writes; "5 和 " is the gap
    // between two prices. Require the shape of an equation, tightly delimited,
    // and keep it short.
    return tight && value.length <= 40 && /[=+\-*/<>]/.test(value);
  }

  // An explicit, tightly delimited compact expression can juxtapose variables
  // (`uvw`, `abc+def`) or indexed array/DP notation (`dp[n,cap]`, `val[i-1]`, `mem[i][c]`);
  // it need not contain a named function or LaTeX command.
  // Whitespace still sends prose and gaps between prices through the word guard.
  if (
    tight &&
    /[A-Za-z]/.test(value) &&
    /^[A-Za-z0-9()+*/=<>.,|'\[\]-]+$/.test(value)
  ) {
    return true;
  }

  // Reject currency ranges/lists like "$50 to $100", "$50 or $100", "$100, $200",
  // "$50-$100", "$50/$100", or "价格是$50到$100" even when short 2-letter words
  // ("to", "or", "vs", "in", "of") or punctuation sit between the dollar signs.
  if (
    /^\d[\d.,]*(?:\s*(?:k|m|b|bn|mm))?(?:\s*(?:to|or|vs\.?|and|per|in|of|at|by|for|[-–—,/]|到|至|和|或)\s*|\s+)$/i.test(
      value,
    )
  ) {
    return false;
  }

  // Latin prose gives itself away with words. `x + y`, `f(x)` and `E = mc` are
  // all formulas; "5 and the value of " or "50 to " is not.
  if (!tight && /(?:^|\s)(?:to|or|vs|of|in|at|by|on|as|is|if|an|per)(?:\s|$)/i.test(value)) {
    return false;
  }
  const words = value.match(/[A-Za-z]{3,}/g) ?? [];
  const hasMathRelation = /[=<>≤≥≠≈+\-*/]/.test(value);
  return words.every((word) => {
    if (MATH_WORDS.has(word.toLowerCase())) return true;
    // Tightly delimited variable-product formulas like `$W = UIt$`, `$PV = nRT$`,
    // `$F = BIL$`, `$E = qvB$` contain short mixed/uppercase variable products (<= 4 chars).
    return (
      tight &&
      hasMathRelation &&
      word.length <= 4 &&
      (/[A-Z].*[A-Z]|[a-z][A-Z]/.test(word) || !/[aeiouy]/i.test(word))
    );
  });
}

/**
 * `A+BC=(A+B)(A+C)` — an expression with no LaTeX command in it at all, so
 * nothing in the string itself distinguishes maths from a line of code.
 *
 * Only consulted when the surrounding document already contains real maths:
 * in a page about Boolean algebra a backticked `A + AB = A` is a formula, and
 * leaving it in a monospace box next to three rendered siblings looks more
 * broken than leaving all four unrendered.
 */
function looksLikePlainMathExpression(value: string): boolean {
  if (value.length > 60) return false;
  if (!/^[A-Za-z0-9+\-*/=^_(){}[\]., <>|']+$/.test(value)) return false;
  if (!/[+\-*/=]/.test(value)) return false;
  // Operators that only exist in programming languages.
  if (/[=!<>]=|=>|->|&&|\|\||\+\+|--|\/\//.test(value)) return false;
  // `a[i]` is a subscript in code; maths writes `a_i`.
  if (/\[[A-Za-z_][A-Za-z0-9_]*\]/.test(value)) return false;
  // `MAX_LEN` is an identifier; `a_1` is a subscript.
  if (/[A-Za-z]{2,}_[A-Za-z]{2,}/.test(value)) return false;

  // Multi-letter runs are variables juxtaposed for multiplication (`AB`, `BCD`)
  // or named functions — never lowercase words like `npm run dev`.
  const words = value.match(/[A-Za-z]{2,}/g) ?? [];
  return words.every(
    (word) =>
      MATH_WORDS.has(word.toLowerCase()) ||
      (word.length <= 4 && word === word.toUpperCase()),
  );
}

/** A code span whose contents are a formula, not code. */
function backtickedLatex(inner: string, mathContext: boolean): string | null {
  const value = inner.trim();
  if (!value || value.includes(MASK_PREFIX)) return null;

  // The model wrapped an already-delimited formula in backticks.
  const displayWrapped = /^\$\$([\s\S]+)\$\$$/.exec(value);
  if (displayWrapped) return `$$${displayWrapped[1].trim()}$$`;
  const inlineWrapped = /^\$([^$]+)\$$/.exec(value);
  if (inlineWrapped) return `$${inlineWrapped[1].trim()}$`;

  // Bare LaTeX in a code span — `\overline{A+B}=\bar{A}\bar{B}`. Demanding a
  // trigger command keeps `$PATH`, `npm run dev` and `a[i] = b` as code.
  if (value.includes("$")) return null;
  if (!hasTriggerCommand(value)) {
    return mathContext && looksLikePlainMathExpression(value)
      ? `$${value}$`
      : null;
  }
  if (!commandsAreKnown(value) || !bracesBalanced(value)) return null;
  return `$${value}$`;
}

// ---------------------------------------------------------------------------
// delimiter conversion
// ---------------------------------------------------------------------------

/**
 * `\\(x\\)` — a JSON escape that survived one decode too few. Only rewritten
 * when both halves are doubled, so a genuine `\\` line break is left alone.
 */
function normalizeDoubledDelimiters(text: string): string {
  let result = text;
  if (/\\\\\(/.test(result) && /\\\\\)/.test(result)) {
    result = result.replace(/\\\\([()])/g, "\\$1");
  }
  if (/\\\\\[/.test(result) && /\\\\\]/.test(result)) {
    result = result.replace(/\\\\([[\]])/g, "\\$1");
  }
  return result;
}

/**
 * `\[` and `\]` are also CommonMark's escapes for literal square brackets, so
 * a bare reference marker `\[1\]` arrives looking exactly like display math.
 * Demand more than a plausible body: real structure, or at least an operator
 * joining two terms.
 */
function looksLikeDisplayMath(body: string): boolean {
  if (!plausibleMathBody(body, true)) return false;
  if (LATEX_STRUCTURE_RE.test(body)) return true;
  return /[=+\-*/<>]/.test(body) && /[A-Za-z0-9]/.test(body);
}

function convertBracketDelimiters(text: string): string {
  return text.replace(/\\\[([\s\S]*?)\\\]/g, (match, expr: string) => {
    const body = expr.trim();
    if (!looksLikeDisplayMath(body)) return match;
    return `\n$$\n${body}\n$$\n`;
  });
}

function convertParenDelimiters(text: string): string {
  return text
    .split("\n")
    .map((line) => {
      // Inside a table row a greedy `\(a | b\)` would merge two cells.
      const pattern = /^\s*\|/.test(line)
        ? /\\\(([^\n|]*?)\\\)/g
        : /\\\(([^\n]*?)\\\)/g;
      return line.replace(pattern, (match, expr: string) => {
        const body = expr.trim();
        if (!body || /(?<!\\)\$/.test(body)) return match;
        return `$${body}$`;
      });
    })
    .join("\n");
}

// ---------------------------------------------------------------------------
// bare LaTeX
// ---------------------------------------------------------------------------

const MATH_PUNCTUATION = new Set([
  "+",
  "-",
  "*",
  "/",
  "=",
  "^",
  "_",
  "<",
  ">",
  "(",
  ")",
  "[",
  "]",
  ",",
  ".",
  "!",
  "'",
  ":",
  ";",
]);

/**
 * After a space, does the formula continue? An operator, a digit, a control
 * sequence or a lone variable keeps it going; an English word ends it, so
 * `\alpha is large` wraps only `\alpha`.
 */
function continuesAfterSpace(line: string, spaceIndex: number): boolean {
  const next = line[spaceIndex + 1];
  if (!next) return false;
  if (next === "\\") {
    const cmd = /^\\([a-zA-Z]+)/.exec(line.slice(spaceIndex + 1));
    return !cmd || isKnownLatexCommand(cmd[1]);
  }
  if (/[0-9]/.test(next)) return true;
  if ("+-*/=^_<>".includes(next)) return true;
  if (/[A-Za-z]/.test(next)) {
    const after = line[spaceIndex + 2];
    return !after || !/[A-Za-z]/.test(after);
  }
  return false;
}

function scanFragmentEnd(
  line: string,
  start: number,
  stopAtPipe: boolean,
): number {
  let i = start;
  let depth = 0;

  while (i < line.length) {
    const ch = line[i];

    if (ch === "\\") {
      const cmd = /^\\([a-zA-Z]+)/.exec(line.slice(i));
      if (cmd) {
        if (!isKnownLatexCommand(cmd[1])) break;
        i += cmd[0].length;
        continue;
      }
      // `\{`, `\\`, `\,` — an escaped single character.
      if (i + 1 >= line.length) break;
      i += 2;
      continue;
    }

    if (ch === "{") {
      depth += 1;
      i += 1;
      continue;
    }
    if (ch === "}") {
      if (depth === 0) break;
      depth -= 1;
      i += 1;
      continue;
    }

    // Inside a group anything goes — `\text{速度}` is legitimate.
    if (depth > 0) {
      if (ch === "`" || ch === "$" || ch === "|" || ch === "@") break;
      i += 1;
      continue;
    }

    if (/[A-Za-z0-9]/.test(ch) || MATH_PUNCTUATION.has(ch)) {
      i += 1;
      continue;
    }
    if (ch === "|") {
      if (stopAtPipe) break;
      i += 1;
      continue;
    }
    if (ch === " ") {
      if (!continuesAfterSpace(line, i)) break;
      i += 1;
      continue;
    }
    break;
  }

  if (depth !== 0) return start;
  // Trailing sentence punctuation belongs to the prose, not the formula.
  while (i > start && " ,.;:!".includes(line[i - 1])) i -= 1;
  return i;
}

/** `2\pi` — a coefficient written straight onto the command. */
function scanFragmentStart(line: string, commandIndex: number): number {
  let i = commandIndex;
  while (i > 0 && /[0-9]/.test(line[i - 1])) i -= 1;
  return i;
}

function wrapBareLatexInLine(line: string): string {
  if (!line.includes("\\")) return line;

  const stopAtPipe = /^\s*\|/.test(line);
  let out = "";
  let i = 0;

  while (i < line.length) {
    if (line[i] !== "\\") {
      out += line[i];
      i += 1;
      continue;
    }

    const cmd = /^\\([a-zA-Z]+)/.exec(line.slice(i));
    if (
      !cmd ||
      cmd[1] === "begin" ||
      cmd[1] === "end" ||
      !isMathTriggerCommand(cmd[1])
    ) {
      const width = cmd ? cmd[0].length : 2;
      out += line.slice(i, i + width);
      i += width;
      continue;
    }

    const start = scanFragmentStart(line, i);
    const end = scanFragmentEnd(line, i, stopAtPipe);
    const fragment = line.slice(start, end);

    if (
      end <= i ||
      fragment.includes("$") ||
      fragment.includes("`") ||
      fragment.includes(MASK_PREFIX) ||
      !commandsAreKnown(fragment) ||
      !bracesBalanced(fragment)
    ) {
      out += cmd[0];
      i += cmd[0].length;
      continue;
    }

    out = out.slice(0, out.length - (i - start)) + `$${fragment}$`;
    i = end;
  }

  return out;
}

const KATEX_MATH_ENVIRONMENTS = new Set([
  "aligned",
  "alignedat",
  "align",
  "align*",
  "alignat",
  "alignat*",
  "array",
  "bmatrix",
  "Bmatrix",
  "cases",
  "dcases",
  "rcases",
  "equation",
  "equation*",
  "gather",
  "gather*",
  "gathered",
  "matrix",
  "multline",
  "multline*",
  "pmatrix",
  "smallmatrix",
  "split",
  "subarray",
  "vmatrix",
  "Vmatrix",
  "CD",
  "eqnarray",
  "eqnarray*",
  "flalign",
  "flalign*",
]);

/**
 * `\begin{aligned} ... \end{aligned}` written with no delimiters around it —
 * common from models that assume the host renders full LaTeX.
 */
function wrapBareEnvironments(text: string): string {
  return text.replace(
    /\\begin\{([a-zA-Z*]+)\}[\s\S]*?\\end\{\1\}/g,
    (match, envName: string) =>
      KATEX_MATH_ENVIRONMENTS.has(envName) && commandsAreKnown(match)
        ? `\n$$\n${match.trim()}\n$$\n`
        : match,
  );
}

function wrapBareLatex(text: string): string {
  // Promoting an environment creates a `$$` block of its own; mask it before
  // the per-line pass or `\begin{aligned}` gets wrapped a second time, as
  // `$\begin{aligned}$`, and KaTeX is handed an environment with no body.
  const promoted = maskSpans(wrapBareEnvironments(text), MATH_SPAN_RE, "ENV");
  return promoted.restore(
    promoted.masked.split("\n").map(wrapBareLatexInLine).join("\n"),
  );
}

// ---------------------------------------------------------------------------
// bare ASCII math (polynomials / exponents / prime derivatives without `$`)
// ---------------------------------------------------------------------------

const URL_OR_MD_LINK_DEST_RE = /https?:\/\/[^\s<>()]+|\]\([^)\n]+\)/g;
const BARE_ASCII_CARET_RE = /(?<!\[)[A-Za-z0-9)\]]\^(?:\{[^{}\n]+\}|-?[0-9A-Za-z]+)/;
const BARE_ASCII_PRIME_CALL_RE =
  /(?<![A-Za-z0-9_])([fghyFGHuUvVPQ])('{1,3})\(\s*[A-Za-z0-9+\-*/^_.,\s]{1,24}\s*\)/;

function parensBalanced(fragment: string): boolean {
  let depth = 0;
  for (let i = 0; i < fragment.length; i += 1) {
    if (fragment[i] === "(") depth += 1;
    else if (fragment[i] === ")") {
      depth -= 1;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

function isAsciiMathWord(word: string): boolean {
  if (word.length <= 1) return true;
  if (MATH_WORDS.has(word.toLowerCase())) return true;
  // Standard differentials / short variable products (`dx`, `dy`, `dt`, `dz`)
  if (/^d[xyztu]$/i.test(word)) return true;
  return false;
}

function isAsciiMathTokenAt(line: string, index: number, direction: 1 | -1): boolean {
  const ch = line[index];
  if (!ch) return false;
  if (/[0-9+\-*/=^_<>()']/.test(ch)) return true;
  if (ch === "," || ch === ".") {
    const neighbor = line[index + direction];
    return Boolean(neighbor && /[A-Za-z0-9\s]/.test(neighbor));
  }
  if (/[A-Za-z]/.test(ch)) {
    let start = index;
    let end = index + 1;
    while (start > 0 && /[A-Za-z]/.test(line[start - 1])) start -= 1;
    while (end < line.length && /[A-Za-z]/.test(line[end])) end += 1;
    const word = line.slice(start, end);
    if (isAsciiMathWord(word)) return true;
    // Allow coefficient-variable monomials like `3x`, `2xy` when digit precedes or `^` follows
    if (word.length <= 2 && ((start > 0 && /[0-9]/.test(line[start - 1])) || line[end] === "^")) {
      return true;
    }
    // Allow script identifiers like `x_hat`, `(A^T)_ij`, `a_ji`, `A^Tb` when preceded by `_` or `^`
    // and anchored to a single-char variable, digit, or closing group `)`/`]`.
    if (
      start >= 2 &&
      (line[start - 1] === "_" || line[start - 1] === "^") &&
      (/[)\]}]/.test(line[start - 2]) ||
        (/[A-Za-z0-9]/.test(line[start - 2]) &&
          (start === 2 || !/[A-Za-z]/.test(line[start - 3]))))
    ) {
      return true;
    }
    return false;
  }
  return false;
}

function scanAsciiMathBounds(
  line: string,
  seedStart: number,
  seedEnd: number,
  stopAtPipe: boolean,
): [number, number] {
  let left = seedStart;
  while (left > 0) {
    const ch = line[left - 1];
    if (ch === "$" || ch === "`" || ch === "@" || ch === "\\" || (stopAtPipe && ch === "|")) break;
    if (ch === " ") {
      // Only cross a space if another valid math token lies immediately to the left.
      let probe = left - 1;
      while (probe > 0 && line[probe - 1] === " ") probe -= 1;
      if (probe > 0 && isAsciiMathTokenAt(line, probe - 1, -1)) {
        left = probe;
        continue;
      }
      break;
    }
    if (ch === "{" || ch === "}") {
      left -= 1;
      continue;
    }
    if (isAsciiMathTokenAt(line, left - 1, -1)) {
      left -= 1;
      continue;
    }
    break;
  }

  let right = seedEnd;
  let braceDepth = 0;
  for (let k = left; k < seedEnd; k += 1) {
    if (line[k] === "{") braceDepth += 1;
    else if (line[k] === "}") braceDepth = Math.max(0, braceDepth - 1);
  }
  while (right < line.length) {
    const ch = line[right];
    if (ch === "$" || ch === "`" || ch === "@" || ch === "\\" || (stopAtPipe && ch === "|")) break;
    if (ch === "{") {
      braceDepth += 1;
      right += 1;
      continue;
    }
    if (ch === "}") {
      if (braceDepth === 0) break;
      braceDepth -= 1;
      right += 1;
      continue;
    }
    if (braceDepth > 0) {
      right += 1;
      continue;
    }
    if (ch === " ") {
      let probe = right;
      while (probe < line.length && line[probe] === " ") probe += 1;
      if (probe < line.length && isAsciiMathTokenAt(line, probe, 1)) {
        right = probe;
        continue;
      }
      break;
    }
    if (ch === "_" || ch === "^") {
      // Consume complete script atoms (`_hat`, `_ij`, `^Tb`, `^{-1}`) so scanning
      // never stops mid-script leaving a dangling trailing `_` or `^`.
      const scriptMatch =
        ch === "_"
          ? /^_(?:\{[^{}\n]+\}|[A-Za-z0-9]+)/.exec(line.slice(right))
          : /^\^(?:\{[^{}\n]+\}|-?[A-Za-z0-9]+)/.exec(line.slice(right));
      if (scriptMatch) {
        right += scriptMatch[0].length;
        continue;
      }
      if (line[right + 1] === "(") {
        right += 1;
        continue;
      }
      break;
    }
    if (isAsciiMathTokenAt(line, right, 1)) {
      right += 1;
      continue;
    }
    break;
  }

  while (left < right && " ,.;:!?_^".includes(line[left])) left += 1;
  while (right > left && " ,.;:!?_^".includes(line[right - 1])) right -= 1;
  // Trim stray leading/trailing unmatched parentheses from surrounding prose like "(f'(2))".
  while (left < right && line[left] === "(" && !parensBalanced(line.slice(left, right))) {
    left += 1;
  }
  while (right > left && line[right - 1] === ")" && !parensBalanced(line.slice(left, right))) {
    right -= 1;
  }
  return [left, right];
}

function hasUnclosedDollarBefore(line: string, index: number): boolean {
  let open = false;
  for (let i = 0; i < index; i += 1) {
    if (line[i] === "\\") {
      i += 1;
      continue;
    }
    if (line[i] === "$") open = !open;
  }
  return open;
}

function wrapBareAsciiMathInLine(line: string): string {
  if (!line.includes("^") && !line.includes("'")) return line;
  if (!BARE_ASCII_CARET_RE.test(line) && !BARE_ASCII_PRIME_CALL_RE.test(line)) {
    return line;
  }

  const urls = maskSpans(line, URL_OR_MD_LINK_DEST_RE, "URL");
  const work = urls.masked;
  const stopAtPipe = /^\s*\|/.test(work);
  const ranges: Array<[number, number]> = [];

  const collect = (regex: RegExp) => {
    const global = new RegExp(regex.source, "g");
    let m: RegExpExecArray | null;
    while ((m = global.exec(work)) !== null) {
      if (hasUnclosedDollarBefore(work, m.index)) continue;
      const [start, end] = scanAsciiMathBounds(work, m.index, m.index + m[0].length, stopAtPipe);
      if (end <= start) continue;
      const frag = work.slice(start, end);
      if (
        frag.includes("$") ||
        frag.includes("`") ||
        frag.includes(MASK_PREFIX) ||
        /^[_^]|[_^]$/.test(frag) ||
        !bracesBalanced(frag) ||
        !parensBalanced(frag)
      ) {
        continue;
      }
      ranges.push([start, end]);
    }
  };

  collect(BARE_ASCII_CARET_RE);
  collect(BARE_ASCII_PRIME_CALL_RE);
  if (ranges.length === 0) return line;

  ranges.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  const merged: Array<[number, number]> = [];
  for (const [start, end] of ranges) {
    const prev = merged[merged.length - 1];
    if (!prev || start > prev[1]) {
      merged.push([start, end]);
    } else if (end > prev[1]) {
      prev[1] = end;
    }
  }

  let out = "";
  let cursor = 0;
  for (const [start, end] of merged) {
    out += work.slice(cursor, start) + "$" + work.slice(start, end) + "$";
    cursor = end;
  }
  out += work.slice(cursor);
  return urls.restore(out);
}

function wrapBareAsciiMath(text: string): string {
  if (!text.includes("^") && !text.includes("'")) return text;
  return text.split("\n").map(wrapBareAsciiMathInLine).join("\n");
}

// ---------------------------------------------------------------------------
// stray dollars
// ---------------------------------------------------------------------------

/**
 * Escape every `$` that is not delimiting a formula.
 *
 * remark-math pairs dollar signs greedily across a line, so "$5 and $10"
 * renders as the formula "5 and " with both dollars consumed. Left alone that
 * is silent data loss, and it only bites the messages that happen to take the
 * rich renderer — which is why it reads as random.
 */
type MathPlaceholders = { inline: string; display: string };

function escapeStrayDollars(text: string, placeholders?: MathPlaceholders): string {
  let out = "";
  let i = 0;

  while (i < text.length) {
    const ch = text[i];

    if (ch === "\\") {
      out += text.slice(i, i + 2);
      i += 2;
      continue;
    }

    if (ch !== "$") {
      out += ch;
      i += 1;
      continue;
    }

    if (text.startsWith("$$", i)) {
      const close = text.indexOf("$$", i + 2);
      if (close === -1) {
        // Still streaming, or genuinely unbalanced: leave it as written.
        out += placeholders?.display ?? text.slice(i);
        break;
      }
      out += placeholders?.display ?? text.slice(i, close + 2);
      i = close + 2;
      continue;
    }

    const lineEnd = text.indexOf("\n", i + 1);
    const limit = lineEnd === -1 ? text.length : lineEnd;
    // Scan forward for the next unescaped `$` on this line (so `\$` inside math never terminates early).
    let close = -1;
    for (let j = i + 1; j < limit; j += 1) {
      if (text[j] === "\\") {
        j += 1;
        continue;
      }
      if (text[j] === "$") {
        close = j;
        break;
      }
    }

    if (close === -1 || close > limit) {
      // No partner on this line. A lone `$` is currency more often than an
      // unfinished formula, but escaping one mid-stream would flash a
      // backslash at the reader, so leave it: remark-math needs the pair too.
      out += "$";
      i += 1;
      continue;
    }

    const body = text.slice(i + 1, close);
    const tight = !/^\s/.test(body) && !/\s$/.test(body);
    const nextChar = text[close + 1] ?? "";
    // Academic LaTeX spec: `closing_dollar_before_digit: false` — when a closing `$`
    // is immediately followed by a digit (e.g. "$50 to $100", "$50-$100", "$100, $200",
    // "价格是$50到$100"), the second `$` is opening a second currency amount, not closing math.
    const closingBeforeDigitCurrency =
      /\d/.test(nextChar) && !LATEX_STRUCTURE_RE.test(body);

    if (closingBeforeDigitCurrency || !plausibleMathBody(body, tight)) {
      out += placeholders ? "$" : "\\$";
      i += 1;
      continue;
    }

    out += placeholders?.inline ?? `$${body.trim()}$`;
    i = close + 1;
  }

  return out;
}

// ---------------------------------------------------------------------------
// entry points
// ---------------------------------------------------------------------------

function normalizeProse(text: string, mathContext: boolean, placeholders?: MathPlaceholders): string {
  // Unwrap first: this is the one step that reads code spans rather than
  // hiding them.
  let result = text.replace(
    INLINE_CODE_SPAN_RE,
    (match, _ticks: string, inner: string) =>
      backtickedLatex(inner, mathContext) ?? match,
  );

  const code = maskSpans(result, INLINE_CODE_SPAN_RE, "CODE");
  result = code.masked;

  result = normalizeDoubledDelimiters(result);
  // editor.md examples wrap `\( ... \)` inside `$$ ... $$`; strip the inner
  // pair rather than nesting delimiters.
  result = result.replace(
    /\$\$\s*\\\(([\s\S]*?)\\\)\s*\$\$/g,
    (_match, expr: string) => `\n$$\n${expr.trim()}\n$$\n`,
  );
  result = convertBracketDelimiters(result);
  result = convertParenDelimiters(result);

  result = result.replace(MATH_SPAN_RE, (span) => {
    if (/\\begin\b|\\end\b|&/.test(span)) return span;
    return span.replace(
      /(^|[\s$=(\[{,:;+\-])\\\\([a-zA-Z]+)(?![a-zA-Z])/g,
      (command, prefix: string, name: string) =>
        name.length > 1 && isKnownLatexCommand(name) ? `${prefix}\\${name}` : command,
    );
  });
  const math = maskSpans(result, MATH_SPAN_RE, "MATH");
  const afterLatex = math.restore(wrapBareLatex(math.masked));
  const mathAfterLatex = maskSpans(afterLatex, MATH_SPAN_RE, "MATHB");
  result = mathAfterLatex.restore(wrapBareAsciiMath(mathAfterLatex.masked));
  if (placeholders) {
    result = maskStreamingUnclosedMathInProse(result, placeholders);
  }
  result = escapeStrayDollars(result, placeholders);

  return code.restore(result);
}

function maskStreamingUnclosedMathInProse(
  prose: string,
  placeholders: MathPlaceholders,
): string {
  let out = prose;
  const lastOpenBracket = out.lastIndexOf("\\[");
  if (lastOpenBracket !== -1) {
    const afterBracket = out.slice(lastOpenBracket + 2);
    if (!afterBracket.includes("\\]")) {
      out = out.slice(0, lastOpenBracket) + placeholders.display;
    }
  }
  const lastOpenParen = out.lastIndexOf("\\(");
  if (lastOpenParen !== -1) {
    const afterParen = out.slice(lastOpenParen + 2);
    if (!afterParen.includes("\\)") && !afterParen.includes("\n")) {
      out = out.slice(0, lastOpenParen) + placeholders.inline;
    }
  }
  return out;
}

/**
 * Mask an incomplete trailing `\(...` or `\[...` span during active streaming
 * so raw TeX delimiters never flicker before the closing delimiter arrives.
 */
export function maskStreamingUnclosedMath(
  content: string,
  placeholders: MathPlaceholders = { inline: "…", display: "\n\n…\n\n" },
): string {
  if (!content || (!content.includes("\\(") && !content.includes("\\["))) {
    return content;
  }
  return mapMarkdownProse(content, (prose) => {
    const code = maskSpans(prose, INLINE_CODE_SPAN_RE, "CODE");
    return code.restore(maskStreamingUnclosedMathInProse(code.masked, placeholders));
  });
}

/**
 * Rewrite a model's maths into delimiters remark-math reads correctly.
 * Idempotent: running it on its own output is a no-op.
 */
export function normalizeMathMarkup(content: string, placeholders?: MathPlaceholders): string {
  if (!content) return content;
  const value = String(content);
  // Decided once for the whole document, not per paragraph: the evidence that
  // a page is about maths is usually in a different paragraph from the
  // undecorated expression that needs the benefit of the doubt.
  const mathContext =
    /\$\$/.test(value) ||
    hasInlineMathCandidate(value) ||
    hasBareLatexTrigger(value);
  return mapMarkdownProse(value, (text) => normalizeProse(text, mathContext, placeholders));
}

/**
 * Does a `$...$` pair in this text read as a formula? Mirrors the decision
 * `escapeStrayDollars` makes, so renderer routing and rendering agree.
 */
export function hasInlineMathCandidate(content: string): boolean {
  if (!content.includes("$")) return false;
  const withoutEscaped = content.replace(/\\\$/g, "");
  for (const match of withoutEscaped.matchAll(/\$([^$\n]{1,400})\$/g)) {
    const body = match[1];
    const nextChar = withoutEscaped[(match.index ?? 0) + match[0].length] ?? "";
    if (/\d/.test(nextChar) && !LATEX_STRUCTURE_RE.test(body)) continue;
    const tight = !/^\s/.test(body) && !/\s$/.test(body);
    if (plausibleMathBody(body, tight)) return true;
  }
  return false;
}

/**
 * Wrap a bare LaTeX formula in `$...$` only when it does not already carry
 * explicit math delimiters (`$`, `$$`, `\(...\)`, `\[...\]`) or an outer
 * `\begin{...}` environment — preventing `$\(...\)$` double-wrap parse errors.
 */
export function ensureMathDelimited(raw: string): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) return "";
  if (
    trimmed.includes("$") ||
    trimmed.includes("\\(") ||
    trimmed.includes("\\[") ||
    /\\begin\s*\{/.test(trimmed)
  ) {
    return trimmed;
  }
  return `$${trimmed}$`;
}

/**
 * Does this text contain bare LaTeX `normalizeMathMarkup` would wrap? Used to
 * route between the cheap renderer and the KaTeX one, so it has to agree with
 * the normaliser: under-reporting means the formula never reaches KaTeX, while
 * over-reporting only costs a plugin load.
 */
export function hasBareLatexTrigger(content: string): boolean {
  if (!content.includes("\\")) return false;
  for (const match of content.matchAll(/\\([a-zA-Z]+)/g)) {
    if (isMathTriggerCommand(match[1])) return true;
  }
  return false;
}

/**
 * Does this text contain unambiguous bare ASCII math (`f(x) = x^3 - 3x^2 + 2`,
 * `f'(2)`) outside fenced code / inline code spans that `normalizeMathMarkup`
 * will wrap in `$...$`?
 */
export function hasBareAsciiMathTrigger(content: string): boolean {
  if (!content || (!content.includes("^") && !content.includes("'"))) return false;
  let found = false;
  mapMarkdownProse(content, (prose) => {
    if (found) return prose;
    const withoutCode = prose
      .replace(INLINE_CODE_SPAN_RE, "")
      .replace(URL_OR_MD_LINK_DEST_RE, "");
    for (const line of withoutCode.split("\n")) {
      const m1 = BARE_ASCII_CARET_RE.exec(line);
      if (m1 && !hasUnclosedDollarBefore(line, m1.index)) {
        found = true;
        break;
      }
      const m2 = BARE_ASCII_PRIME_CALL_RE.exec(line);
      if (m2 && !hasUnclosedDollarBefore(line, m2.index)) {
        found = true;
        break;
      }
    }
    return prose;
  });
  return found;
}
