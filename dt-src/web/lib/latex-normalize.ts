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

import { fromMarkdown } from "mdast-util-from-markdown";
import type { Nodes } from "mdast";
import {
  hasCompleteMathOperands,
  isKnownLatexCommand,
  isMathTriggerCommand,
  KATEX_MATH_ENVIRONMENTS,
  repairCompactLatex,
} from "./latex-commands";
import { displayFenceLine, DOLLAR_MATH_SPAN_RE as MATH_SPAN_RE, mapMarkdownProse } from "./markdown-fences";

export { mapMarkdownProse };

const INLINE_CODE_SPAN_RE = /(?<!`)(`+)(?!`)((?:(?!\1)[^\n])+?)\1(?!`)/g;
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
  "argmax",
  "argmin",
  "sqrt",
  "abs",
]);
// Statistics and linear-algebra names. `Var(X)` and `Cov(X, Y)` are ordinary
// prose to the Latin-word heuristic unless these are known, which used to make
// `escapeStrayDollars` turn `$Var(N)$` back into literal source. Most are also
// English words or keywords ("$52k mean, $48k median", `var x = 1`), so they
// only count when written as a call.
const FUNCTION_NAMES = new Set([
  "var",
  "cov",
  "corr",
  "std",
  "sd",
  "mean",
  "median",
  "mode",
  "prob",
  "pdf",
  "cdf",
  "pmf",
  "mgf",
  "rank",
  "tr",
  "trace",
  "span",
  "ker",
  "deg",
]);

/** Is every Latin word of at least `minLength` letters in `value` maths? */
function wordsAreMath(
  value: string,
  minLength: number,
  allow: (word: string) => boolean = () => false,
): boolean {
  for (const match of value.matchAll(/[A-Za-z]+/g)) {
    const word = match[0];
    if (word.length < minLength) continue;
    const name = word.toLowerCase();
    if (MATH_WORDS.has(name) || allow(word)) continue;
    // Actuarial notation calls these with brackets (`Var[X]`, `Cov[X, Y]`),
    // and a bracket is just as reliable a sign of a call as a parenthesis.
    const called = /^\s*[(\[]/.test(value.slice(match.index + word.length));
    if (FUNCTION_NAMES.has(name) && called) continue;
    return false;
  }
  return true;
}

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
const WINDOWS_FILE_TOKEN = /\b[A-Za-z]:\\[^\s<>"，。！？；]+/g;

function plausibleMathBody(body: string, tight: boolean): boolean {
  const value = body.trim();
  if (!value || value.includes("\n\n")) return false;
  if (value.includes(MASK_PREFIX)) return false;
  // A comparison can end immediately before the real opener, as in "$5=$x$".
  if (/^[-+−]?\d[\d.,]*\s*[:：=<>≤≥≠≈×÷−→⇒]+$/.test(value)) return false;
  if (/^\d[\d.,]*\s*[-+*/]\s*\p{Script=Han}+[，。；：！？]/u.test(value)) return false;
  // A mixed escape in a range, as in "$5-\$10；计算$x$".
  if (/^\d[\d.,]*\s*[-+–—/]\s*\\\$\d[\d.,]*(?:[，。；：！？]|[.,:;!?]\s)/.test(body)) {
    return false;
  }
  // The second dollar can open an adjacent equation ("Cost $5. x=$x$").
  if (
    /^\d[\d,]*(?:\.\d+)?(?:\s*(?:USD|CAD|AUD|HKD))?(?:[，。；！？]|[.,:;!?]\s|\/[\u4e00-\u9fff])/.test(body) &&
    (/[=:\s，。；：]$/.test(body) || /[，。；！？][\u4e00-\u9fff]/.test(body))
  ) {
    return false;
  }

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

  // `$5-$10`: the closing dollar follows the operator of a price range, not a
  // formula that was never finished.
  // A standalone sign in an explanation of signs is a complete expression.
  // Preserve the price-range guard when the next character is a digit.
  if (tight && /^[+−-]$/.test(value)) return true;
  if (/[+\-*/]$/.test(value)) return false;

  // A price followed by a currency word (`$5 USD + TAX OR $10 USD + TAX.`) is
  // prose even when the currency words are uppercase abbreviations and the
  // connector is capitalised. The body starts with an amount and a currency
  // token, not notation.
  if (/^\d[\d.,]*\s+[A-Za-z]{2,}(?:\s|[+\-*/]|$)/.test(value)) return false;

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

  if (CJK_RE.test(value)) {
    // "速度 = 路程/时间" is a formula a Chinese tutor writes; "5 和 " is the gap
    // between two prices. Require the shape of an equation, tightly delimited,
    // and keep it short.
    return tight && value.length <= 40 && /[=+\-*/<>]/.test(value);
  }

  // A bare abbreviation the writer put in dollars (`$MSE$`, `$RMSE$`, `$AIC$`,
  // `$MSE(x)$`) is notation, not prose. A phrase of capitalised words still has
  // spaces in it, which keeps `$THIS IS PROSE$` on the prose side.
  if (/^[A-Z]{2,6}(?:\s*\([^()]*\))?$/.test(value)) return true;

  // Several abbreviations joined by operators (`$SST=SSE+SSR$`,
  // `$GDP=C+I+G+NX$`, `$SST/(n-1)=0.148/4=0.037$`) are an identity, not prose.
  if (
    /[=+\-*/<>]/.test(value) &&
    /^[A-Za-z0-9\s()[\]{}.,:;'!+\-*/=<>\\^_]+$/.test(value) &&
    wordsAreMath(value, 2, (word) => /^[A-Z]{2,6}$/.test(word))
  ) {
    return true;
  }

  // An explicit, tightly delimited compact expression can juxtapose variables
  // (`uvw`, `abc+def`) or indexed array/DP notation (`dp[n,cap]`, `val[i-1]`, `mem[i][c]`);
  // it need not contain a named function or LaTeX command.
  // Whitespace still sends prose and gaps between prices through the word guard.
  if (
    tight &&
    value.length <= 60 &&
    /[A-Za-z]/.test(value) &&
    /^[A-Za-z0-9()+*/=<>.,|'\[\]-]+$/.test(value)
  ) {
    return true;
  }

  // Length is evidence of prose, not of notation. A list of numbers joined by
  // commas and control spaces (`$120,\ 145,\ …\ 340$`) has no word for
  // `wordsAreMath` to judge and no `\word` for the structure test to settle,
  // so keep the length bound only for bodies that contain letters in any script.
  if (value.length > 60 && (CJK_RE.test(value) || /\p{L}/u.test(value))) {
    return false;
  }

  // Latin prose gives itself away with words. `x + y`, `f(x)` and `E = mc` are
  // all formulas; "5 and the value of " or "50 to " is not.
  if (!tight && /(?:^|\s)(?:to|or|vs|of|in|at|by|on|as|is|if|an|per)(?:\s|$)/i.test(value)) {
    return false;
  }
  const hasMathRelation = /[=<>≤≥≠≈+\-*/]/.test(value);
  return wordsAreMath(
    value,
    3,
    (word) =>
      // Tightly delimited variable-product formulas like `$W = UIt$`, `$PV = nRT$`,
      // `$F = BIL$`, `$E = qvB$` contain short mixed/uppercase variable products (<= 4 chars).
      tight &&
      hasMathRelation &&
      word.length <= 4 &&
      (/[A-Z].*[A-Z]|[a-z][A-Z]/.test(word) || !/[aeiouy]/i.test(word)),
  );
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
  if (!value || value.includes(MASK_PREFIX) || value.includes("`")) return null;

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
  "−",
  "×",
  "·",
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
  if ("+-−×·*/=^_<>".includes(next)) return true;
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
  if (i > 0 && /[-−]/.test(line[i - 1]) && !/[A-Za-z0-9_)}\]\\]/.test(line[i - 2] ?? "")) i -= 1;
  return i;
}

/** Look up group and script context once, including for backtracked starts. */
function blockedFragmentStarts(line: string): Uint8Array {
  const blocked = new Uint8Array(line.length);
  let depth = 0;
  let previous = "";
  let escaped = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    blocked[i] = Number(depth > 0 || previous === "^" || previous === "_");
    if (!escaped && ch === "{") depth += 1;
    if (!escaped && ch === "}") depth = Math.max(0, depth - 1);
    if (ch !== " " && ch !== "\t") previous = escaped ? "" : ch;
    escaped = !escaped && ch === "\\";
  }
  return blocked;
}

function wrapBareLatexInLine(line: string): string {
  if (!line.includes("\\")) return line;

  // Closed spans are masked already. Never synthesize a second delimiter
  // around the partial command in a still-open formula.
  const tail = pendingFormulaTail(line);
  if (tail) line = line.slice(0, -tail.length);

  const blocked = blockedFragmentStarts(line);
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

    let start = scanFragmentStart(line, i);
    if (/^(?:times|cdot|div|leq?|geq?|neq?|approx|pm)$/.test(cmd[1])) {
      const [left] = scanAsciiMathBounds(line, i, i, stopAtPipe);
      const operand = line.slice(left, i).trimEnd();
      if (GROUPED_SCRIPT_SEED.test(operand) && bracesBalanced(operand) && hasCompleteMathOperands(operand)) {
        start = left;
      }
    }
    const end = scanFragmentEnd(line, i, stopAtPipe);
    const fragment = line.slice(start, end);

    // Reconsider this whole fragment on the next chunk. Retrying an inner
    // command now could wrap a suffix (e.g. \times\s) on its own.
    if (
      end > i &&
      !blocked[start] &&
      (/[_^]\s*$/.test(fragment) ||
        (/\\(?:[dtc]?frac|sqrt|[dt]?binom|overset|underset|math(?:rm|bf|sf|bb|it|cal|frak|tt)|[A-Za-z]{1,2}$)(?![A-Za-z])/.test(fragment) &&
          !hasCompleteMathOperands(fragment)))
    ) {
      out += line.slice(i, end);
      i = end;
      continue;
    }

    if (
      end <= i ||
      blocked[start] ||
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

  return out + tail;
}

/**
 * `\begin{aligned} ... \end{aligned}` written with no delimiters around it —
 * common from models that assume the host renders full LaTeX.
 */
function wrapBareEnvironments(text: string): string {
  return text.replace(
    /\\begin\{([a-zA-Z*]+)\}[\s\S]*?\\end\{\1\}/g,
    (match, envName: string, offset: number) =>
      KATEX_MATH_ENVIRONMENTS.has(envName) && commandsAreKnown(match) &&
      !pendingFormulaTail(text.slice(text.lastIndexOf("\n", offset) + 1, offset + 1))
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

const URL_OR_MD_LINK_DEST_RE = /!?\[[^\]\n]{0,512}\]\([^)\n]*\)|https?:\/\/[^\s<>()]+|\]\([^)\n]+\)/g;
const BARE_ASCII_CARET_RE = /(?<!\[)[A-Za-z0-9)\]]\^(?:\{[^{}\\\n]+\}|-?[0-9A-Za-z]+)/;
const ASCII_MATH_SEED = /[\^']|_[{\\]/;
// Simple one-token subscripts already go through the Markdown-aware pass.
// An isolated control word in a superscript must stay in its original group.
const SCRIPT_BASE = /(?<![A-Za-z0-9_\\/.@'"\[{:])(?:\d+(?:\.\d+)?)?(?:[A-Za-z]|[xyzt]{2})'?/;
const GROUPED_SUBSCRIPT = /_(?:\{(?!(?:\d+(?:\.\d+)?|[A-Za-z])\}(?![_^]))|(?=\\[a-zA-Z])|[0-9A-Za-z]\^(?:\{|(?=\\[a-zA-Z])))/;
const NESTED_POWER = /\^\{(?=[^\\{}$\n]*(?:[_^]\{|\\(?:[dt]?frac|sqrt)\b))/;
const GROUPED_SCRIPT_SEED = new RegExp(
  SCRIPT_BASE.source + "(?:" + GROUPED_SUBSCRIPT.source + "|" + NESTED_POWER.source + ")",
);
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
  if (/[0-9+\-−×÷*/=^_<>()']/.test(ch)) return true;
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
    if (ch === "\\" && (braceDepth > 0 || /[_^]/.test(line[right - 1]))) {
      const command = /^\\([A-Za-z]+|[{}])/.exec(line.slice(right));
      if (!command || !isKnownLatexCommand(command[1])) break;
      right += command[0].length;
      continue;
    }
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
      if (line[right + 1] === "{" || line[right + 1] === "\\") {
        // Walk the entire group with braceDepth, including nested subscripts.
        right += 1;
        continue;
      }
      const scriptMatch = ch === "_"
        ? /^_[A-Za-z0-9]+/.exec(line.slice(right))
        : /^\^-?[A-Za-z0-9]+/.exec(line.slice(right));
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

// A single price must not suppress a following unmarked symbol as if it
// were the start of an unfinished equation. Require a prose boundary.
function priceBeforeSymbol(text: string): boolean {
  const boundary = /^[-+−]?\d[\d,.]*(?:[，。；：！？]|[.,:;!?]\s|\/\p{L}+|\s+(\p{L}{2,})|\s*(?:[-–—~～+]\s*)?\\?\$\d)/u.exec(text);
  return !!boundary && (!boundary[1] || !MATH_WORDS.has(boundary[1].toLowerCase())) &&
    /\b(?:\d+(?:\.\d+)?)?(?:[A-Za-z]|[xyzt]{2})(?:'?\s*[_^]|'\()/.test(text);
}

function hasUnclosedDollarBefore(line: string, index: number): boolean {
  const before = line.slice(0, index);
  if (
    before.lastIndexOf("\\(") > before.lastIndexOf("\\)") ||
    before.lastIndexOf("\\[") > before.lastIndexOf("\\]")
  ) return true;
  let open: "" | "$" | "$$" = "";
  for (let i = 0; i < index; i += 1) {
    if (line[i] === "\\") {
      i += 1;
      continue;
    }
    if (line[i] === "$") {
      if (!open && priceBeforeSymbol(line.slice(i + 1))) continue;
      if (open !== "$" && i + 1 < index && line[i + 1] === "$") {
        open = open === "$$" ? "" : "$$";
        i += 1;
      } else if (open !== "$$") {
        open = open === "$" ? "" : "$";
      }
    }
  }
  return open !== "";
}

function wrapBareAsciiMathInLine(line: string): string {
  if (!ASCII_MATH_SEED.test(line)) return line;
  if (
    !BARE_ASCII_CARET_RE.test(line) &&
    !BARE_ASCII_PRIME_CALL_RE.test(line) &&
    !GROUPED_SCRIPT_SEED.test(line)
  ) {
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
        /[A-Za-z0-9_@\\]/.test(work[start - 1] ?? "") ||
        /^\.*\//.test(frag) ||
        /^(?:[a-zA-Z]{2,}\/\w+|\w+\/[a-zA-Z]{2,})\/\w/.test(frag) ||
        /^[_^@]|^\.[A-Za-z]/.test(work.slice(end)) ||
        (frag.endsWith("}") && /[a-zA-Z]/.test(work[end] ?? "")) ||
        /^[_^]|[_^]$/.test(frag) ||
        (/[_^]/.test(frag) && !hasCompleteMathOperands(frag)) ||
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
  collect(GROUPED_SCRIPT_SEED);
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
  if (!ASCII_MATH_SEED.test(text)) return text;
  return text.split("\n").map(wrapBareAsciiMathInLine).join("\n");
}

// ---------------------------------------------------------------------------
// display fences that were never closed
// ---------------------------------------------------------------------------

// A display block opens on a line that starts with `$$`; micromark's math flow
// then runs to the closing fence line (a line of dollars alone) or, when there
// is none, to the end of the document.
const DISPLAY_FENCE_OPEN_RE = /^ {0,3}\$\$(?!\s*$)(?!.*\$\$)/;
// An opener this pass already escaped; normalisation must stay idempotent.
const ESCAPED_DISPLAY_FENCE_OPEN_RE = /^ {0,3}\\\$\\\$(?!\s*$)(?!.*\$\$)/;
const DISPLAY_FENCE_BARE_RE = /^ {0,3}\$\$\s*$/;
// A complete multiline display can end directly after its final TeX token.
// Requiring a line of its own made the opening fence look abandoned, while
// another full display on a later line must not be mistaken for its close.
const DISPLAY_FENCE_CLOSE_RE = /^(?: {0,3}\${2,}|[^$]*[^\\$]\$\$)\s*(?:$|[，。！？；,.!?;])/;

/**
 * Keep an abandoned `$$` from eating the rest of the answer.
 *
 * A reply cut at the model's output limit can end inside a display formula;
 * the continuation then starts a new paragraph with no closing fence, and
 * micromark runs one math block over every remaining line. Escape the orphaned
 * fence and mask the line so bare-LaTeX passes do not re-wrap its fragments.
 */
function maskUnclosedDisplayFences(text: string): Mask {
  if (!text.includes("$$") && !text.includes("\\$\\$")) {
    return { masked: text, restore: (value) => value };
  }
  const spans: string[] = [];
  const lines = text.split("\n");
  let changed = false;

  for (let i = 0; i < lines.length; i += 1) {
    let abandoned = false;
    let escape = false;
    if (ESCAPED_DISPLAY_FENCE_OPEN_RE.test(lines[i])) {
      abandoned = true;
    } else if (lines[i].includes("$$")) {
      const leading = DISPLAY_FENCE_OPEN_RE.test(lines[i]) || DISPLAY_FENCE_BARE_RE.test(lines[i]);
      // "求 $$" may also start a multi-line display. Its closing fence
      // must not be escaped as a new abandoned opener.
      if (!leading) {
        const markers = displayFenceLine(lines[i]);
        const first = markers.indexOf("$$");
        if (first === -1 || first !== markers.lastIndexOf("$$")) continue;
      }
      let close = -1;
      for (let j = i + 1; j < lines.length; j += 1) {
        if (DISPLAY_FENCE_CLOSE_RE.test(lines[j])) {
          close = j;
          break;
        }
        if (/^ {0,3}\$\$/.test(lines[j])) break;
        if (!leading && (!lines[j].trim() || displayFenceLine(lines[j]).includes("$$"))) break;
      }
      if (close !== -1) {
        i = close;
        continue;
      }
      if (!leading) continue;
      abandoned = true;
      escape = true;
    }
    if (!abandoned) continue;
    changed = true;
    spans.push(escape ? lines[i].replace("$$", "\\$\\$") : lines[i]);
    lines[i] = `${MASK_PREFIX}ABANDONED_FENCE${spans.length - 1}${MASK_SUFFIX}`;
  }

  if (!changed) return { masked: text, restore: (value) => value };
  const placeholder = new RegExp(
    `${MASK_PREFIX}ABANDONED_FENCE(\\d+)${MASK_SUFFIX}`,
    "g",
  );
  return {
    masked: lines.join("\n"),
    restore: (value) =>
      value.replace(placeholder, (_m, idx: string) => spans[Number(idx)] ?? ""),
  };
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

/** Called with complete math and code masked, so their closers cannot start a new span. */
function pendingFormulaTail(line: string): string {
  for (const [open, close] of [["\\(", "\\)"], ["\\[", "\\]"]]) {
    const start = line.lastIndexOf(open);
    if (start > line.lastIndexOf(close)) return line.slice(start);
  }
  const match = /(?<![\\$])(\${1,2})(?!\$)((?:[^\\$\n]|\\[^\n])*\\?)(\$?)$/.exec(line);
  if (!match) return "";
  if (match[1] === "$$") return match[0];
  const body = match[2].replace(/^ +/, "");
  if (!body || match[3]) return "";

  // A number alone can still be a price. Wait for evidence of math, and
  // keep ranges, per-item costs and fees like "$10+shipping" readable.
  const amount = /^[-−+]?\d+(?:,\d{3})*(?:\.\d+)?/.exec(body);
  if (amount) {
    const rest = body.slice(amount[0].length).trimStart();
    if (/^\\[([]/.test(rest)) return "";
    if (/^[kKmMbB](?:$|[\s.,，。;；])/.test(rest)) return "";
    if (!rest || /^(?:[-+–—−×÷*/=]\s*)?(?:\\?\$|\p{Script=Han}|[a-zA-Z]{2,})/u.test(rest)) return "";
    if (/^[-–—−]\s*\d+(?:\.\d+)?(?:$|\s+\p{L})/u.test(rest)) return "";
    if (/^[-+×÷*/−]\s*[\d,.]+\s+\p{L}/u.test(rest)) return "";
    if (/^[-+−×÷*/^_=<>\\]|^[a-zA-Z](?![a-zA-Z])/.test(rest)) return match[0];
    return "";
  }

  const unsigned = body.replace(/^[-−+]/, "");
  if (/^\{[A-Z_][A-Z_0-9]*\}/.test(unsigned)) return "";
  if (!unsigned || /^[\\([{α-ωΑ-Ω∑∫√∞]/.test(unsigned)) return match[0];
  if (/^[a-zA-Z]\s+[a-zA-Z]{2,}/.test(unsigned) && !wordsAreMath(unsigned, 2)) return "";
  if (/^[a-zA-Z](?=$|[-\s^_=+*/('′{\\<>×−÷,:!²³])/.test(unsigned)) return match[0];
  if ("\t\f\b\r".includes(unsigned[0])) return match[0];
  const word = /^[a-z]+/.exec(unsigned)?.[0];
  if (word) {
    if (
      (MATH_WORDS.has(word) || /^[dt]?frac$/.test(word)) &&
      /^(?:$|[0-9_^{([])/.test(unsigned.slice(word.length))
    ) return match[0];
    if (
      word === unsigned &&
      ["dfrac", "tfrac", "frac", "sqrt", "sin", "cos", "tan"].some((cmd) => cmd.startsWith(word))
    ) {
      return match[0];
    }
  }
  const slash = body.indexOf("\\");
  if (slash >= 0 && !/\p{L}{2}/u.test(body.slice(0, slash)) && hasTriggerCommand(body)) {
    return match[0];
  }
  return "";
}

/**
 * Hold the active inline expression before bare-TeX recovery can turn one
 * unfinished equation into several spans. A plain price like $5 stays visible.
 */
export function bufferStreamingInlineMath(
  content: string,
  placeholders: MathPlaceholders = { inline: "…", display: "…" },
): string {
  const last = content.slice(content.lastIndexOf("\n") + 1);
  if (!last.includes("$") && !content.includes("$$")) return content;
  return mapMarkdownProse(content, (text) => {
    const code = maskSpans(text, INLINE_CODE_SPAN_RE, "CODE");
    const math = maskSpans(escapeStrayDollars(code.masked), MATH_SPAN_RE, "MATH");
    const display = math.masked.lastIndexOf("$$");
    if (display >= 0 && math.masked[display - 1] !== "\\") {
      const tail = code.restore(math.restore(math.masked.slice(display)));
      // An abandoned display must not swallow a later paragraph or fence.
      const boundary = tail.search(/\r?\n[ \t]*\r?\n/);
      return text.slice(0, -tail.length) + placeholders.display +
        (boundary < 0 ? "" : tail.slice(boundary));
    }
    if (!content.endsWith(text)) return text;
    const tail = pendingFormulaTail(math.masked.slice(math.masked.lastIndexOf("\n") + 1));
    if (!tail) return text;
    const replacement = tail.startsWith("$$") ? placeholders.display : placeholders.inline;
    return text.slice(0, -code.restore(math.restore(tail)).length) + replacement;
  });
}

/**
 * micromark closes a math span on a dollar run matching its opener, even
 * for a TeX currency symbol (\$). A two-dollar inline fence lets the inner
 * single dollar reach KaTeX. Matching spaces are stripped by the parser
 * and keep a trailing literal dollar separate from the closing fence.
 * Apply only at render time so storage, copy and source lines stay intact.
 */
export function protectMathDollarsForRemark(content: string): string {
  if (!content.includes("\\$") && !content.includes("$$")) return content;
  return mapMarkdownProse(content, (text) => {
    const code = maskSpans(text, INLINE_CODE_SPAN_RE, "CODE");
    const safe = code.masked.replace(MATH_SPAN_RE, (span) => {
      if (span.startsWith("$$")) return span;
      // Split $x$$y$ only for micromark. The original TeX and copied
      // Markdown stay intact, including literal dollars inside a formula.
      return span.slice(1, -1).split(/(?<!\\)\$\$/).map((body) =>
        body.includes("\\$") && plausibleMathBody(body, true)
          ? "$$ " + body + " $$"
          : "$" + body + "$",
      ).join("\u200B");
    });
    return code.restore(safe);
  });
}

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
      // micromark also pairs with an escaped dollar or a dollar after
      // a soft line break. Protect prices before either can close them.
      const another = text.indexOf("$", i + 1);
      const rest = text.slice(i + 1, limit);
      const literal = /^(?:[-+−]?\d|[A-Z_][A-Z_0-9]+(?:[,;.]|\s+[a-z]{2,}))/.test(rest);
      const mayPair =
        (another >= 0 && !/\r?\n[ \t]*\r?\n/.test(text.slice(i + 1, another))) ||
        rest.includes(MASK_PREFIX + "CODE") ||
        priceBeforeSymbol(rest);
      out += literal && mayPair && !placeholders && !pendingFormulaTail(text.slice(i, limit))
        ? "\\$" : "$";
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

    // With "$10 $x$", the space belongs to the price and the next
    // dollar opens a formula. A padded but complete "$10 $" stays math.
    let priceBeforeMath = false;
    if (/^[-+−]?\d[\d,.]*(?:\s*[-+–—/]\s*\\\$\d[\d,.]*)?\s+$/.test(body)) {
      const tail = text.slice(close, limit);
      const following = /^\$((?:\\.|[^\\$\n])+?)\$/.exec(tail)?.[1];
      priceBeforeMath =
        tail.startsWith("$$") ||
        (following
          ? plausibleMathBody(following, following === following.trim())
          : pendingFormulaTail(tail) === tail);
    }
    if (closingBeforeDigitCurrency || priceBeforeMath || !plausibleMathBody(body, tight)) {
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

/**
 * Is this slash-containing token a file path or URL rather than division?
 *
 * `\S*[\/\\]\S*` treats the whole of `1/(1+θ)` as a path and protects the
 * maths around it. Require a shape only a path has: a drive or `./`/`../`/
 * root prefix, a scheme, two separators, or a separator followed by a file
 * extension.
 */
function looksLikePathToken(value: string): boolean {
  // A decimal after an opener can look like a file extension, even if
  // the delimiter touches an assignment (x=\(1.2x ...).
  if (/(?:^|[^\\])\\[([]/.test(value)) return false;
  return (
    /^(?:[A-Za-z]:[\\/]|\.{1,2}[\\/]|\/)/.test(value) ||
    /:\/\//.test(value) ||
    (value.match(/[\\/]/g)?.length ?? 0) >= 2 ||
    /^[\w.-]+[\\/][\w.-]+$/.test(value) ||
    /[\\/][^\\/]*\.[A-Za-z0-9]{1,8}(?:[?#].*)?$/.test(value)
  );
}

/**
 * Collect interior `[openBrace + 1, closeBrace]` spans of TeX script/command
 * brace groups (`x^{...}`, `x_{...}`, `\cmd{...}`, or `{...\cmd...}`) so bare
 * script recovery never injects `$...$` inside an open brace group (#3332).
 */
function collectTexGroupInteriors(content: string): [number, number][] {
  if (!content.includes("{")) return [];
  const groups: [number, number][] = [];
  let depth = 0;
  let groupStart = -1;
  let lastClosedTexGroupEnd = -1;
  let escaped = false;
  for (let i = 0; i < content.length; i += 1) {
    const ch = content[i];
    if (ch === "\n") {
      if (depth > 0 && groupStart >= 0) groups.push([groupStart + 1, i]);
      depth = 0;
      groupStart = -1;
      lastClosedTexGroupEnd = -1;
      escaped = false;
      continue;
    }
    if (escaped) {
      escaped = false;
      continue;
    }
    if (ch === "\\") {
      escaped = true;
      continue;
    }
    if (ch === "{") {
      if (depth > 0) {
        depth += 1;
        continue;
      }
      let p = i - 1;
      while (p >= 0 && (content[p] === " " || content[p] === "\t")) p -= 1;
      const precededByScriptOrChainedArg =
        p >= 0 &&
        (content[p] === "^" ||
          content[p] === "_" ||
          (content[p] === "}" && p + 1 === lastClosedTexGroupEnd));
      let precededByCommand = false;
      if (p >= 0 && /[A-Za-z]/.test(content[p])) {
        let q = p;
        while (q >= 0 && /[A-Za-z]/.test(content[q])) q -= 1;
        precededByCommand = q >= 0 && content[q] === "\\";
      }
      if (precededByScriptOrChainedArg || precededByCommand) {
        depth = 1;
        groupStart = i;
      }
      continue;
    }
    if (ch === "}" && depth > 0) {
      depth -= 1;
      if (depth === 0 && groupStart >= 0) {
        groups.push([groupStart + 1, i]);
        lastClosedTexGroupEnd = i + 1;
        groupStart = -1;
      }
    }
  }
  if (depth > 0 && groupStart >= 0) {
    groups.push([groupStart + 1, content.length]);
  }
  return groups;
}

/**
 * Recover only single-letter scripted symbols; never rewrite Markdown code,
 * links, URLs or paths. Longer identifiers and unfinished scripts stay literal.
 * Routing uses this same transform so a recovered symbol always reaches KaTeX.
 */
export function wrapBareScriptMath(content: string): string {
  if (!/\b[A-Za-z]'?[_^]/.test(content)) return content;
  const scriptedSymbol =
    /(?<![\p{L}\p{N}_\\/.@'"{}^:])[A-Za-z]'?(?:[_^](?:\{(?:\d+(?:\.\d+)?|[A-Za-z])\}|\d+|[A-Za-z])){1,2}(?![\p{L}\p{N}_{}^'"@:\-]|\.[\p{L}\p{N}])/gu;
  const prose: [number, number][] = [];
  const visit = (node: Nodes): void => {
    // Text inside links is intentionally left alone too. Positions refer to
    // the original source, so the output preserves the original Markdown.
    if (["link", "linkReference", "image", "imageReference"].includes(node.type)) {
      return;
    }
    if (node.type === "text") {
      const start = node.position?.start.offset;
      const end = node.position?.end.offset;
      if (start !== undefined && end !== undefined) prose.push([start, end]);
    } else if ("children" in node) {
      node.children.forEach(visit);
    }
  };
  // Markdown can pair the underscores in `R'_L … B_{0.707}` as emphasis.
  // Mask candidate subscripts with a single code unit for parsing only, so
  // the resulting positions still refer to the original text.
  const parseSource = content.replace(scriptedSymbol, (symbol) => symbol.replaceAll("_", "\uE000"));
  visit(fromMarkdown(parseSource));
  const protectedRanges: [number, number][] = [];
  // Literal dollars in code must not pair with real math outside it.
  // Keep the same positions as the Markdown AST.
  const hideCode = (span: string) => span.replace(/[^\n]/g, " ");
  const proseOnly = mapMarkdownProse(
    content,
    (text) => text.replace(INLINE_CODE_SPAN_RE, hideCode),
    hideCode,
  );
  for (const pattern of [
    MATH_SPAN_RE,
    /<code\b[^>]*>[\s\S]*?<\/code>|<pre\b[^>]*>[\s\S]*?<\/pre>|\b(?:[a-z][a-z0-9+.-]*:\/\/|www\.)\S+/gi,
    /^ {0,3}\\\$\\\$(?!\s*$)(?!.*\$\$)[^\n]*/gm,
  ]) {
    for (const match of proseOnly.matchAll(pattern)) {
      protectedRanges.push([match.index, match.index + match[0].length]);
    }
  }
  for (const match of content.matchAll(/\S*[\/\\]\S*/g)) {
    if (looksLikePathToken(match[0])) {
      protectedRanges.push([match.index, match.index + match[0].length]);
    }
  }
  protectedRanges.sort((a, b) => a[0] - b[0]);
  const texGroupInteriors = collectTexGroupInteriors(content);
  // Only unpaired dollars in prose can start unfinished streaming math.
  // Code/links and complete math must not suppress later bare symbols.
  let proseIndex = 0;
  let protectedIndex = 0;
  const unfinished: [number, number][] = [];
  for (const match of content.matchAll(/(?<!\\)(?:\$|\\[([])/g)) {
    const offset = match.index;
    while (proseIndex < prose.length && prose[proseIndex][1] <= offset) proseIndex++;
    while (
      protectedIndex < protectedRanges.length && protectedRanges[protectedIndex][1] <= offset
    ) protectedIndex++;
    if (
      !prose[proseIndex] || prose[proseIndex][0] > offset ||
      (protectedRanges[protectedIndex] && protectedRanges[protectedIndex][0] <= offset)
    ) continue;
    const newline = content.indexOf("\n", offset);
    const end = newline === -1 ? content.length : newline;
    if (match[0] !== "$" || !priceBeforeSymbol(content.slice(offset + 1, end))) {
      unfinished.push([offset, end]);
    }
  }
  protectedRanges.push(...unfinished);
  protectedRanges.sort((a, b) => a[0] - b[0]);
  proseIndex = 0;
  protectedIndex = 0;
  let texGroupIndex = 0;
  return content.replace(
    scriptedSymbol,
    (symbol, offset: number) => {
      const end = offset + symbol.length;
      while (proseIndex < prose.length && prose[proseIndex][1] <= offset) proseIndex++;
      while (
        protectedIndex < protectedRanges.length && protectedRanges[protectedIndex][1] <= offset
      ) protectedIndex++;
      while (
        texGroupIndex < texGroupInteriors.length &&
        texGroupInteriors[texGroupIndex][1] <= offset
      ) texGroupIndex++;
      const range = prose[proseIndex];
      const protectedRange = protectedRanges[protectedIndex];
      const texGroup = texGroupInteriors[texGroupIndex];
      if (
        !range || offset < range[0] || end > range[1] ||
        (protectedRange && protectedRange[0] < end) ||
        (texGroup && texGroup[0] <= offset && offset < texGroup[1])
      ) return symbol;
      // `1-F_L(u)`: an uppercase symbol with a letter script, after a minus or
      // before an argument list, is maths. A lowercase symbol is usually an
      // identifier (`f_0()`), and an uppercase one with a numeric script is
      // usually an identifier too (`E_1()`), so both keep their written shape.
      const name = symbol.replace(/[{}]/g, "");
      if (
        (content[end] === "(" || content[offset - 1] === "-") &&
        !(/^[A-Z]/.test(symbol) && /[_^][A-Za-z]/.test(name))
      ) {
        return symbol;
      }
      // Duplicate subscripts/superscripts are not valid LaTeX.
      if (
        (symbol.match(/_/g)?.length ?? 0) > 1 ||
        (symbol.match(/\^/g)?.length ?? 0) > 1
      ) return symbol;
      return `$${symbol}$`;
    },
  );
}

function normalizeProse(text: string, mathContext: boolean, placeholders?: MathPlaceholders): string {
  // Unwrap first: this is the one step that reads code spans rather than
  // hiding them.
  let result = text.replace(
    INLINE_CODE_SPAN_RE,
    (match, _ticks: string, inner: string) =>
      backtickedLatex(inner, mathContext) ?? match,
  );

  const code = maskSpans(result, INLINE_CODE_SPAN_RE, "CODE");
  const paths = maskSpans(code.masked, WINDOWS_FILE_TOKEN, "PATH");
  result = repairCompactLatex(paths.masked);

  const abandoned = placeholders
    ? { masked: result, restore: (value: string) => value }
    : maskUnclosedDisplayFences(result);
  result = abandoned.masked;
  result = normalizeDoubledDelimiters(result);
  // editor.md examples wrap `\( ... \)` inside `$$ ... $$`; strip the inner
  // pair rather than nesting delimiters.
  result = result.replace(
    /\$\$\s*\\\(([\s\S]*?)\\\)\s*\$\$/g,
    (_match, expr: string) => `\n$$\n${expr.trim()}\n$$\n`,
  );
  result = convertBracketDelimiters(result);
  result = convertParenDelimiters(result);

  // A price paired with a real opener would hide only half of that formula
  // from the bare-command pass. Disambiguate before masking either span.
  if (/\$[-+−\d \t]|[ \t]\$/.test(result)) result = escapeStrayDollars(result, placeholders);

  result = result.replace(MATH_SPAN_RE, (span) => {
    if (/\\begin\b|\\end\b|&/.test(span)) return span;
    const unescaped = span.replace(
      /(^|[\s$=(\[{,:;+\-])\\\\([a-zA-Z]+)(?![a-zA-Z])/g,
      (command, prefix: string, name: string) =>
        name.length > 1 && isKnownLatexCommand(name) ? `${prefix}\\${name}` : command,
    );
    return unescaped === span ? span : repairCompactLatex(unescaped);
  });
  const math = maskSpans(result, MATH_SPAN_RE, "MATH");
  const afterLatex = math.restore(wrapBareLatex(math.masked));
  const mathAfterLatex = maskSpans(afterLatex, MATH_SPAN_RE, "MATHB");
  result = mathAfterLatex.restore(wrapBareAsciiMath(mathAfterLatex.masked));
  if (placeholders) {
    result = maskStreamingUnclosedMathInProse(result, placeholders);
  }
  result = escapeStrayDollars(result, placeholders);

  return code.restore(paths.restore(abandoned.restore(result)));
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
      const boundary = afterBracket.search(/\r?\n[ \t]*\r?\n/);
      out = out.slice(0, lastOpenBracket) + placeholders.display +
        (boundary < 0 ? "" : afterBracket.slice(boundary));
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
  const value = placeholders ? bufferStreamingInlineMath(String(content), placeholders) : String(content);
  // Decided once for the whole document, not per paragraph: the evidence that
  // a page is about maths is usually in a different paragraph from the
  // undecorated expression that needs the benefit of the doubt.
  const mathContext =
    /\$\$/.test(value) ||
    hasInlineMathCandidate(value) ||
    hasBareLatexTrigger(value);
  const normalized = mapMarkdownProse(value, (text) =>
    normalizeProse(text, mathContext, placeholders),
  );
  return placeholders ? normalized : wrapBareScriptMath(normalized);
}

/**
 * Does a `$...$` pair in this text read as a formula? Mirrors the decision
 * `escapeStrayDollars` makes, so renderer routing and rendering agree.
 */
export function hasInlineMathCandidate(content: string): boolean {
  if (!content.includes("$")) return false;
  const withoutEscaped = content.replace(/\\\$/g, "");
  // Reconsider the second dollar as an opener after rejecting a price gap.
  for (const match of withoutEscaped.matchAll(/(?=\$([^$\n]{1,400})\$)/g)) {
    const body = match[1];
    const nextChar = withoutEscaped[(match.index ?? 0) + body.length + 2] ?? "";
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
  if (!content.includes("\\") && !/[\t\f\x08\r]|frac|sqrt/.test(content)) return false;
  return hasTriggerCommand(repairCompactLatex(content.replace(WINDOWS_FILE_TOKEN, "")));
}

/**
 * Does this text contain unambiguous bare ASCII math (`f(x) = x^3 - 3x^2 + 2`,
 * `f'(2)`) outside fenced code / inline code spans that `normalizeMathMarkup`
 * will wrap in `$...$`?
 */
export function hasBareAsciiMathTrigger(content: string): boolean {
  if (!content || !ASCII_MATH_SEED.test(content)) return false;
  let found = false;
  mapMarkdownProse(content, (prose) => {
    if (found) return prose;
    const withoutCode = prose.replace(INLINE_CODE_SPAN_RE, "").replace(WINDOWS_FILE_TOKEN, "");
    for (const line of withoutCode.split("\n")) {
      if (wrapBareAsciiMathInLine(line) !== line) {
        found = true;
        break;
      }
    }
    return prose;
  });
  return found;
}
