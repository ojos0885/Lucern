const CAPSULE_BARE_LATEX_RE =
  /\\(?:xi|Xi|lambda|Lambda|sigma|Sigma|alpha|beta|gamma|Gamma|delta|Delta|theta|Theta|mu|pi|Pi|phi|Phi|psi|Psi|omega|Omega|epsilon|varepsilon|rho|tau|det|sqrt|frac|dfrac|tfrac|cfrac|binom|dbinom|tbinom|displaystyle|overset|underset|stackrel|sum|int|lim|log|exp|sin|cos|tan|operatorname|mathbb|mathcal|mathbf|mathrm|text|bar|hat|vec|tilde|cdot|times|mid|in|notin|subset|forall|exists|partial|nabla|approx|sim|le|leq|ge|geq|neq|to|rightarrow|infty)\b/;

function hasOddPrecedingBackslashes(text: string, idx: number): boolean {
  let count = 0;
  for (let i = idx - 1; i >= 0 && text[i] === "\\"; i -= 1) {
    count += 1;
  }
  return count % 2 === 1;
}

const CURRENCY_PROSE_WORDS = new Set([
  "and",
  "or",
  "to",
  "for",
  "of",
  "in",
  "on",
  "at",
  "by",
  "from",
  "with",
  "per",
  "each",
  "is",
  "are",
  "was",
  "were",
  "the",
  "if",
  "when",
  "then",
  "while",
  "but",
  "as",
  "than",
  "over",
  "under",
  "between",
  "about",
  "around",
  "into",
  "out",
  "up",
  "down",
  "only",
  "just",
  "now",
  "today",
  "more",
  "less",
]);

function classifyCurrencyDollar(
  text: string,
  idx: number,
  isStreaming: boolean,
): "yes" | "no" | "pending" {
  const after = text.slice(idx + 1);
  if (!after) return isStreaming ? "pending" : "no";
  const numMatch = /^(\d[\d,]*(?:\.\d+)?)/.exec(after);
  if (!numMatch) return "no";
  const tail = after.slice(numMatch[0].length);
  // Immediately closed (or space-padded) numeric token like `$0$`, `$1$`, `$3.14$`, `$0 $` is inline math.
  if (/^\s*\$/.test(tail)) return "no";
  // Mid-stream: hold `$0` / `$100` / `$1, 2` / `$30 mph` / `$50k` / `$1/m` at chunk edge until disambiguated.
  if (
    isStreaming &&
    (!tail ||
      /^[\d,.\s]+$/.test(tail) ||
      /^\s+[A-Za-z]{1,6}$/.test(tail) ||
      /^[A-Za-z]{1,4}$/.test(tail) ||
      /^\/[A-Za-z]{1,2}$/.test(tail) ||
      tail === "+" ||
      tail === "-" ||
      tail === "/")
  ) {
    return "pending";
  }
  // Obvious currency suffixes immediately after digits:
  // - ranges `$10-$20`, `$10 - $20`
  // - rates `$50/month`, `$10/hr`
  // - thresholds `$50+ for ...`, `$100+,`
  // - magnitude/currency suffixes `$50k `, `$10M.`, `$100USD `
  if (/^\s*-\s*\$/.test(tail)) return "yes";
  if (/^\/[A-Za-z]{2,}(?![A-Za-z]*\$)/.test(tail)) return "yes";
  if (/^[+-](?:[\s,.;:!?)\]\u4e00-\u9fff，。；：！？]|$)/.test(tail)) return "yes";
  if (/^(?:[kKmMbBtT]|[A-Za-z]{2,4})(?:[\s,.;:!?)\]\u4e00-\u9fff，。；：！？]|$)/.test(tail)) {
    return "yes";
  }
  // Digit immediately followed by variable/math operator (`$2x$`, `$10^2$`, `$3+1$`) is math.
  // Closing `)` / `]` are excluded so parenthesized currency `($100)` / `[$50]` stays currency.
  if (tail && /^[A-Za-z\\^_{}=<>±×÷·+\-*/([]/.test(tail)) return "no";
  // Whitespace followed by math operator while streaming (`$100` + ` + `).
  if (isStreaming && tail && /^\s+[\\^_{}=<>±×÷·+\-*/]/.test(tail)) {
    if (/^\s+[+\-*/]\s*\$/.test(tail)) return "yes";
    if (/^\s+[+\-*/]\s*$/.test(tail)) return "pending";
    return "no";
  }
  const lineEnd = tail.indexOf("\n");
  const sameLine = lineEnd === -1 ? tail : tail.slice(0, lineEnd);
  const nextDollar = sameLine.indexOf("$");
  if (nextDollar >= 0) {
    const inner = numMatch[1] + sameLine.slice(0, nextDollar);
    const afterClose = sameLine.slice(nextDollar + 1);
    if (/[\\^_{}=<>±×÷·+\-*/]/.test(inner)) {
      if (/[+\-*/]\s*$/.test(inner) && afterClose && /^\d/.test(afterClose)) {
        return "yes";
      }
      return "no";
    }
    if (inner.length <= 24 && !/\s$/.test(inner) && /^[\dA-Za-z,.\s;:]+$/.test(inner)) {
      const words = (inner.match(/[A-Za-z]+/g) ?? []).map((w) => w.toLowerCase());
      if (!words.some((w) => CURRENCY_PROSE_WORDS.has(w))) {
        if (isStreaming && !afterClose) return "pending";
        if (!afterClose || /^[\s\u4e00-\u9fff.,;:!?，。；：！？)）\]】」》]/.test(afterClose)) {
          return "no";
        }
      }
    }
  }
  return "yes";
}

function isCurrencyDollar(text: string, idx: number): boolean {
  return classifyCurrencyDollar(text, idx, false) === "yes";
}

/**
 * Normalize inline math delimiters in prerequisite concept capsules, anchor quotes,
 * and breadcrumb previews so KaTeX renders cleanly, currency `$100` never collides with
 * math `$...$`, and raw `$f(\xi)$` / `\(f(\xi)\)` strings never leak to the UI.
 */
export function normalizeConceptCapsuleMath(raw: string): string {
  let text = String(raw || "").trim();
  if (!text) return "";
  text = text.replace(
    /`\s*(\$\$?[^`\n]+?\$\$?|\\\([^`\n]+?\\\)|\\\[[^`\n]+?\\\])\s*`/g,
    "$1",
  );

  // Mask remaining inline code spans (e.g. `` `echo $HOME` ``) so shell `$` stays literal.
  const codeSlots: string[] = [];
  text = text.replace(/`[^`\n]+`/g, (match) => {
    const idx = codeSlots.push(match) - 1;
    return `\uE022NC_${idx}\uE023`;
  });

  text = text.replace(/\\\(([\s\S]+?)\\\)/g, (_m, inner: string) => `$${inner.trim()}$`);
  text = text.replace(/\\\[([\s\S]+?)\\\]/g, (_m, inner: string) => `$${inner.trim()}$`);
  text = text.replace(/\$\$([\s\S]+?)\$\$/g, (_m, inner: string) => `$${inner.trim()}$`);

  // Currency-aware left-to-right scan: tighten genuine math spans without pairing currency `$100`
  // or nuking valid `$...$` spans when an unrelated currency `$` appears on the same line.
  let out = "";
  let hasMathSpan = false;
  let i = 0;
  while (i < text.length) {
    if (text[i] !== "$" || hasOddPrecedingBackslashes(text, i)) {
      out += text[i];
      i += 1;
      continue;
    }
    if (isCurrencyDollar(text, i)) {
      out += "$";
      i += 1;
      continue;
    }
    const lineEnd = text.indexOf("\n", i + 1);
    const limit = lineEnd === -1 ? text.length : lineEnd;
    let close = -1;
    for (let j = i + 1; j < limit; j += 1) {
      if (text[j] === "\\" && j + 1 < limit) {
        j += 1;
        continue;
      }
      if (text[j] === "$") {
        close = j;
        break;
      }
    }
    if (close !== -1) {
      const inner = text.slice(i + 1, close).trim();
      if (inner) {
        out += `$${inner}$`;
        hasMathSpan = true;
      }
      i = close + 1;
      continue;
    }
    // Unclosed `$` to end of line: salvage math-like tail cleanly instead of stripping all `$`.
    const tail = text.slice(i + 1, limit).trim();
    if (tail && tail.length <= 160 && (CAPSULE_BARE_LATEX_RE.test(tail) || /[\\^_{}=()A-Za-z0-9]/.test(tail))) {
      out += `$${tail}$`;
      hasMathSpan = true;
    } else if (tail) {
      out += tail;
    }
    i = limit;
  }

  let result = out;
  if (!hasMathSpan && CAPSULE_BARE_LATEX_RE.test(result)) {
    result = result.replace(
      /((?:\\?[A-Za-z0-9_^{}()[\]=+\-*/.,|']+(?:\s*(?:=|≤|≥|<|>|\+|-)\s*\\?[A-Za-z0-9_^{}()[\]=+\-*/.,|']+)*)*\\[A-Za-z]+(?:\{[^}]*\})*(?:[A-Za-z0-9_^{}()[\]=+\-*/.,|']*)*)/g,
      (match) => `$${match.trim()}$`,
    );
  }

  return codeSlots.length > 0
    ? result.replace(/\uE022NC_(\d+)\uE023/g, (_m, idx) => codeSlots[Number(idx)] ?? "")
    : result;
}

function readTexGroup(
  tex: string,
  startIdx: number,
): { content: string; nextIdx: number } | null {
  let i = startIdx;
  while (i < tex.length && /\s/.test(tex[i])) i += 1;
  if (i >= tex.length) return null;

  if (tex[i] === "{") {
    let depth = 1;
    let j = i + 1;
    while (j < tex.length && depth > 0) {
      if (tex[j] === "\\" && j + 1 < tex.length) {
        j += 2;
        continue;
      }
      if (tex[j] === "{") depth += 1;
      else if (tex[j] === "}") depth -= 1;
      j += 1;
    }
    if (depth !== 0) return null;
    return { content: tex.slice(i + 1, j - 1), nextIdx: j };
  }

  if (tex[i] === "\\") {
    const cmdMatch = /^\\(?:[A-Za-z]+|.)/.exec(tex.slice(i));
    if (!cmdMatch) return null;
    return { content: cmdMatch[0], nextIdx: i + cmdMatch[0].length };
  }

  return { content: tex[i], nextIdx: i + 1 };
}

function isWrappedInOuterDelimiters(expr: string): boolean {
  const s = expr.trim();
  if (s.length < 2) return false;
  const open = s[0];
  const close = open === "(" ? ")" : open === "[" ? "]" : "";
  if (!close || s[s.length - 1] !== close) return false;
  let depth = 0;
  for (let i = 0; i < s.length; i += 1) {
    if (s[i] === "\\" && i + 1 < s.length) {
      i += 1;
      continue;
    }
    if (s[i] === open) depth += 1;
    else if (s[i] === close) depth -= 1;
    if (depth === 0 && i < s.length - 1) return false;
  }
  return depth === 0;
}

const ATOMIC_DENOMINATOR_RE =
  /^(?:\d+(?:\.\d+)?|[A-Za-z]'*(?:_(?:\{[^{}]+\}|[A-Za-z0-9])|\^(?:\{[^{}]+\}|[A-Za-z0-9]))*'*|\\[A-Za-z]+(?:_(?:\{[^{}]+\}|[A-Za-z0-9])|\^(?:\{[^{}]+\}|[A-Za-z0-9]))*|[A-Za-z]'*\([^()]+\))$/;

function repairUnbalancedBraces(tex: string): string {
  let out = "";
  let depth = 0;
  for (let i = 0; i < tex.length; i += 1) {
    const ch = tex[i];
    if (ch === "\\" && i + 1 < tex.length) {
      out += ch + tex[i + 1];
      i += 1;
      continue;
    }
    if (ch === "{") {
      depth += 1;
      out += ch;
    } else if (ch === "}") {
      if (depth > 0) {
        depth -= 1;
        out += ch;
      }
    } else {
      out += ch;
    }
  }
  if (depth > 0) {
    out += "}".repeat(depth);
  }
  return out;
}

function needsFractionParens(expr: string, position: "num" | "den"): boolean {
  const s = expr.trim();
  if (!s || isWrappedInOuterDelimiters(s)) return false;

  if (position === "den" && !ATOMIC_DENOMINATOR_RE.test(s)) {
    return true;
  }

  let parenDepth = 0;
  let bracketDepth = 0;
  let braceDepth = 0;
  let sawTopLevelBackslash = false;

  for (let i = 0; i < s.length; i += 1) {
    const ch = s[i];
    if (ch === "\\" && i + 1 < s.length) {
      const cmdMatch = /^\\[A-Za-z]+/.exec(s.slice(i));
      const cmd = cmdMatch?.[0] ?? "";
      if (parenDepth === 0 && bracketDepth === 0 && braceDepth === 0) {
        if (
          cmd === "\\pm" ||
          cmd === "\\mp" ||
          cmd === "\\cdot" ||
          cmd === "\\times" ||
          cmd === "\\div"
        ) {
          return true;
        }
        if (position === "den" && i > 0) {
          sawTopLevelBackslash = true;
        }
      }
      i += cmd ? cmd.length - 1 : 1;
      continue;
    }

    if (ch === "(") parenDepth += 1;
    else if (ch === ")" && parenDepth > 0) parenDepth -= 1;
    else if (ch === "[") bracketDepth += 1;
    else if (ch === "]" && bracketDepth > 0) bracketDepth -= 1;
    else if (ch === "{") braceDepth += 1;
    else if (ch === "}" && braceDepth > 0) braceDepth -= 1;
    else if (parenDepth === 0 && bracketDepth === 0 && braceDepth === 0) {
      if (ch === "+" || ch === "=" || ch === "<" || ch === ">" || ch === "," || ch === ";" || ch === "/") {
        return true;
      }
      if (ch === "-" && (position === "den" || i > 0)) {
        return true;
      }
      if (/\s/.test(ch)) {
        return true;
      }
    }
  }

  return sawTopLevelBackslash;
}

function flattenTallTexForBreadcrumb(tex: string, depth = 0): string {
  if (!tex || depth > 8) return tex;

  // 0. Repair any unbalanced braces first so malformed inputs like `$\dfrac{a}{b$` degrade cleanly.
  let s = depth === 0 ? repairUnbalancedBraces(tex) : tex;

  // 1. Flatten multi-row matrices/cases/dcases/rcases/align/gather/split/array blocks into compact single-line notation.
  s = s.replace(
    /\\begin\s*\{((?:[pbBvV]|small)?matrix|[dr]?cases|aligned(?:at)?|align\*?|gather\*?|multline\*?|split|array|eqnarray\*?)\}(?:\{[^}]*\})?([\s\S]*?)\\end\s*\{\1\}/g,
    (_m, env: string, body: string) => {
      const isAlignEnv = /^(?:aligned|alignedat|align\*?|gather\*?|multline\*?|split|eqnarray\*?)$/.test(env);
      const cellSep = isAlignEnv ? " " : ", ";
      const rows = body
        .split(/\\\\(?:\s*\[[^\]]*\])?/)
        .map((row) =>
          row
            .split(/(?<!\\)&/)
            .map((cell) => flattenTallTexForBreadcrumb(cell.trim(), depth + 1))
            .filter(Boolean)
            .join(cellSep),
        )
        .filter(Boolean);
      const joined = rows.join("; ");
      if (env === "pmatrix") return `(${joined})`;
      if (env === "vmatrix") return `|${joined}|`;
      if (env === "Vmatrix") return `\\|${joined}\\|`;
      if (env === "cases" || env === "dcases" || env === "rcases") return `\\{${joined}\\}`;
      if (isAlignEnv) return joined;
      return `[${joined}]`;
    },
  );

  // 2. Flatten infix TeX stacking operators (`{n \choose k}`, `{a \atop b}`) before stripping display macros.
  s = s
    .replace(/\{([^{}]+?)\s*\\choose(?![A-Za-z])\s*([^{}]+?)\}/g, (_m, nPart: string, kPart: string) => {
      const flatN = flattenTallTexForBreadcrumb(nPart.trim(), depth + 1);
      const flatK = flattenTallTexForBreadcrumb(kPart.trim(), depth + 1);
      return `\\mathrm{C}(${flatN},${flatK})`;
    })
    .replace(/\{([^{}]+?)\s*\\atop(?![A-Za-z])\s*([^{}]+?)\}/g, (_m, top: string, bot: string) => {
      const flatTop = flattenTallTexForBreadcrumb(top.trim(), depth + 1);
      const flatBot = flattenTallTexForBreadcrumb(bot.trim(), depth + 1);
      return `(${flatTop}, ${flatBot})`;
    });

  // 3. Remove display-forcing / auto-scaling height macros that cause vertical clipping.
  // Note: TeX control words end before any non-letter (`(?![A-Za-z])`), NOT `\b`,
  // because `\limits_{x\to 0}` is immediately followed by `_` (a JS `\w` char).
  s = s
    .replace(/\\(?:displaystyle|textstyle|scriptstyle|scriptscriptstyle)(?![A-Za-z])\s*/g, "")
    .replace(/\\limits(?![A-Za-z])/g, "\\nolimits")
    .replace(/\\(?:left|right|middle)\s*\./g, "")
    .replace(
      /\\(?:left|right|middle|big|Big|bigg|Bigg|bigl|bigr|Bigl|Bigr|biggl|biggr|Biggl|Biggr)(?![A-Za-z])\s*(?=[()[\]|/\\])/g,
      "",
    )
    .replace(/\\over(?![A-Za-z])/g, "/");

  // 4. Flatten stacked fractions (\dfrac, \frac, \tfrac, \cfrac), binomials, overset/underset,
  //    \substack, and \underbrace/\overbrace.
  let out = "";
  let i = 0;
  while (i < s.length) {
    if (s[i] !== "\\") {
      out += s[i];
      i += 1;
      continue;
    }

    const macroMatch = /^\\([A-Za-z]+)/.exec(s.slice(i));
    if (!macroMatch) {
      out += s.slice(i, i + 2);
      i += 2;
      continue;
    }

    const macro = macroMatch[1];
    let cursor = i + macroMatch[0].length;

    if (macro === "frac" || macro === "dfrac" || macro === "tfrac" || macro === "cfrac") {
      if (macro === "cfrac") {
        const optMatch = /^\s*\[[^\]]*\]/.exec(s.slice(cursor));
        if (optMatch) cursor += optMatch[0].length;
      }
      const numGroup = readTexGroup(s, cursor);
      const denGroup = numGroup ? readTexGroup(s, numGroup.nextIdx) : null;
      if (numGroup && denGroup) {
        const flatNum = flattenTallTexForBreadcrumb(numGroup.content, depth + 1).trim();
        const flatDen = flattenTallTexForBreadcrumb(denGroup.content, depth + 1).trim();
        const wrappedNum = needsFractionParens(flatNum, "num") ? `(${flatNum})` : flatNum;
        const wrappedDen = needsFractionParens(flatDen, "den") ? `(${flatDen})` : flatDen;
        const replacement = `${wrappedNum}/${wrappedDen}`;
        const needsLeadingSpace =
          (/\\[A-Za-z]+$/.test(out) && /^[A-Za-z]/.test(replacement)) ||
          (/\d$/.test(out) && /^\d/.test(replacement));
        const nextChar = s[denGroup.nextIdx] ?? "";
        const needsTrailingSpace =
          /\\[A-Za-z]+$/.test(replacement) && /^[A-Za-z]/.test(nextChar);
        out += `${needsLeadingSpace ? " " : ""}${replacement}${needsTrailingSpace ? " " : ""}`;
        i = denGroup.nextIdx;
        continue;
      }
      if (numGroup) {
        out += flattenTallTexForBreadcrumb(numGroup.content, depth + 1).trim();
        i = numGroup.nextIdx;
        continue;
      }
    } else if (macro === "binom" || macro === "dbinom" || macro === "tbinom") {
      const nGroup = readTexGroup(s, cursor);
      const kGroup = nGroup ? readTexGroup(s, nGroup.nextIdx) : null;
      if (nGroup && kGroup) {
        const flatN = flattenTallTexForBreadcrumb(nGroup.content, depth + 1).trim();
        const flatK = flattenTallTexForBreadcrumb(kGroup.content, depth + 1).trim();
        out += `\\mathrm{C}(${flatN},${flatK})`;
        i = kGroup.nextIdx;
        continue;
      }
    } else if (macro === "overset" || macro === "stackrel" || macro === "underset") {
      const annGroup = readTexGroup(s, cursor);
      const baseGroup = annGroup ? readTexGroup(s, annGroup.nextIdx) : null;
      if (annGroup && baseGroup) {
        const flatAnn = flattenTallTexForBreadcrumb(annGroup.content, depth + 1).trim();
        const flatBase = flattenTallTexForBreadcrumb(baseGroup.content, depth + 1).trim();
        const op = macro === "underset" ? "_" : "^";
        out += `{${flatBase}}${op}{${flatAnn}}`;
        i = baseGroup.nextIdx;
        continue;
      }
    } else if (macro === "substack") {
      const bodyGroup = readTexGroup(s, cursor);
      if (bodyGroup) {
        const parts = bodyGroup.content
          .split(/\\\\(?:\s*\[[^\]]*\])?/)
          .map((p) => flattenTallTexForBreadcrumb(p.trim(), depth + 1))
          .filter(Boolean);
        out += `{${parts.join(", ")}}`;
        i = bodyGroup.nextIdx;
        continue;
      }
    } else if (macro === "underbrace" || macro === "overbrace") {
      const bodyGroup = readTexGroup(s, cursor);
      if (bodyGroup) {
        const flatBody = flattenTallTexForBreadcrumb(bodyGroup.content, depth + 1).trim();
        out += `(${flatBody})`;
        i = bodyGroup.nextIdx;
        continue;
      }
    }

    out += macroMatch[0];
    i = cursor;
  }

  return out.replace(/\s+/g, " ").trim();
}

/**
 * Format an ancestor question for compact single-line breadcrumb pills so tall TeX
 * constructs (`\dfrac`, `\frac`, `\tfrac`, `\displaystyle`, matrices, etc.) render as
 * crisp inline KaTeX without vertical clipping inside truncated breadcrumb buttons.
 */
export function formatBreadcrumbMathPreview(raw: string): string {
  const singleLine = String(raw || "").replace(/\s+/g, " ").trim();
  if (!singleLine) return "";

  const codeSlots: string[] = [];
  const masked = singleLine.replace(/`[^`\n]+`/g, (match) => {
    const idx = codeSlots.push(match) - 1;
    return `\uE020BC_${idx}\uE021`;
  });

  const normalized = normalizeConceptCapsuleMath(masked);
  let out = "";
  let i = 0;

  while (i < normalized.length) {
    if (normalized[i] !== "$" || hasOddPrecedingBackslashes(normalized, i)) {
      out += normalized[i];
      i += 1;
      continue;
    }
    if (isCurrencyDollar(normalized, i)) {
      out += "$";
      i += 1;
      continue;
    }

    let close = -1;
    for (let j = i + 1; j < normalized.length; j += 1) {
      if (normalized[j] === "\\" && j + 1 < normalized.length) {
        j += 1;
        continue;
      }
      if (normalized[j] === "$") {
        close = j;
        break;
      }
    }
    if (close === -1) {
      out += normalized.slice(i + 1);
      break;
    }

    const inner = normalized.slice(i + 1, close);
    const compact = flattenTallTexForBreadcrumb(inner);
    if (compact) {
      out += `$${compact}$`;
    }
    i = close + 1;
  }

  return codeSlots.length > 0
    ? out.replace(/\uE020BC_(\d+)\uE021/g, (_m, idx) => codeSlots[Number(idx)] ?? "")
    : out;
}

/**
 * Count unclosed math delimiters outside code spans.
 */
export function countUnclosedMathDelimiters(text: string): number {
  const cleaned = String(text || "")
    .replace(/```[\s\S]*?```|~~~[\s\S]*?~~~/g, " ")
    .replace(/`[^`\n]+`/g, " ");
  let inSingle = false;
  let inDouble = false;
  let inParen = false;
  let inBracket = false;
  for (let i = 0; i < cleaned.length; i += 1) {
    const ch = cleaned[i];
    if (ch === "\\" && i + 1 < cleaned.length && !hasOddPrecedingBackslashes(cleaned, i)) {
      const nxt = cleaned[i + 1];
      if (!inSingle && !inDouble && !inBracket && nxt === "(" && !inParen) {
        inParen = true;
        i += 1;
        continue;
      }
      if (inParen && nxt === ")") {
        inParen = false;
        i += 1;
        continue;
      }
      if (!inSingle && !inDouble && !inParen && nxt === "[" && !inBracket) {
        inBracket = true;
        i += 1;
        continue;
      }
      if (inBracket && nxt === "]") {
        inBracket = false;
        i += 1;
        continue;
      }
      i += 1;
      continue;
    }
    if (ch === "$" && !hasOddPrecedingBackslashes(cleaned, i)) {
      if (!inSingle && !inParen && !inBracket && cleaned[i + 1] === "$") {
        inDouble = !inDouble;
        i += 1;
        continue;
      }
      if (!inDouble && !inParen && !inBracket) {
        if (!inSingle && isCurrencyDollar(cleaned, i)) continue;
        inSingle = !inSingle;
      }
    }
  }
  return Number(inSingle) + Number(inDouble) + Number(inParen) + Number(inBracket);
}

/**
 * Guarantee zero bare `$` flicker during live streaming AND zero unclosed delimiters after completion.
 *
 * When `isStreaming` is true, any trailing incomplete `$...`, `$$...`, `\(...`, or `\[...`
 * fragment is held back from display until the closing delimiter arrives.
 * When `isStreaming` is false, any leftover orphan delimiter is safely balanced or stripped.
 */
export function sanitizeStreamingMathDisplay(
  raw: string,
  isStreaming: boolean,
): { displayText: string; hasPendingMath: boolean } {
  const source = String(raw || "");
  if (!source) return { displayText: "", hasPendingMath: false };

  let openKind: "single" | "double" | "paren" | "bracket" | null = null;
  let openIdx = -1;
  let codeFenceMarker: "```" | "~~~" | null = null;
  let inInlineCode = false;
  const orphanIndices: number[] = [];

  const stripOrphans = (slice: string, maxIdx: number): string => {
    if (!orphanIndices.length) return slice;
    let out = "";
    let last = 0;
    for (const idx of orphanIndices) {
      if (idx >= maxIdx) break;
      out += slice.slice(last, idx);
      last = idx + 1;
    }
    return out + slice.slice(last);
  };

  for (let i = 0; i < source.length; i += 1) {
    if (!inInlineCode) {
      if (codeFenceMarker === null && (source.startsWith("```", i) || source.startsWith("~~~", i))) {
        codeFenceMarker = source.startsWith("```", i) ? "```" : "~~~";
        i += 2;
        continue;
      }
      if (codeFenceMarker !== null && source.startsWith(codeFenceMarker, i)) {
        codeFenceMarker = null;
        i += 2;
        continue;
      }
    }
    if (codeFenceMarker !== null) continue;
    if (source[i] === "`") {
      inInlineCode = !inInlineCode;
      continue;
    }
    if (inInlineCode) {
      if (source[i] === "\n") inInlineCode = false;
      continue;
    }

    const ch = source[i];
    if (ch === "\\" && !hasOddPrecedingBackslashes(source, i)) {
      if (i + 1 >= source.length) {
        if (isStreaming && openKind === null) {
          return { displayText: stripOrphans(source.slice(0, i), i), hasPendingMath: true };
        }
        continue;
      }
      const nxt = source[i + 1];
      if (openKind === null && nxt === "(") {
        openKind = "paren";
        openIdx = i;
        i += 1;
        continue;
      }
      if (openKind === "paren" && nxt === ")") {
        openKind = null;
        openIdx = -1;
        i += 1;
        continue;
      }
      if (openKind === null && nxt === "[") {
        openKind = "bracket";
        openIdx = i;
        i += 1;
        continue;
      }
      if (openKind === "bracket" && nxt === "]") {
        openKind = null;
        openIdx = -1;
        i += 1;
        continue;
      }
      i += 1;
      continue;
    }

    if (ch === "$" && !hasOddPrecedingBackslashes(source, i)) {
      if (openKind === null) {
        if (source[i + 1] === "$") {
          openKind = "double";
          openIdx = i;
          i += 1;
          continue;
        }
        if (isStreaming && i === source.length - 1) {
          return { displayText: stripOrphans(source.slice(0, i), i), hasPendingMath: true };
        }
        const curr = classifyCurrencyDollar(source, i, isStreaming);
        if (curr === "pending") {
          return {
            displayText: stripOrphans(source.slice(0, i), i).trimEnd(),
            hasPendingMath: true,
          };
        }
        if (curr === "yes") continue;
        openKind = "single";
        openIdx = i;
        continue;
      }
      if (openKind === "double" && source[i + 1] === "$") {
        openKind = null;
        openIdx = -1;
        i += 1;
        continue;
      }
      if (openKind === "single") {
        openKind = null;
        openIdx = -1;
        continue;
      }
    }

    if (ch === "\n" && openKind === "single") {
      // Single-dollar inline math cannot span paragraphs unclosed: record orphan '$' for stripping.
      if (openIdx >= 0) orphanIndices.push(openIdx);
      openKind = null;
      openIdx = -1;
    }
  }

  if (openKind !== null && openIdx >= 0) {
    if (isStreaming) {
      return {
        displayText: stripOrphans(source.slice(0, openIdx), openIdx).trimEnd(),
        hasPendingMath: true,
      };
    }
    const prefix = stripOrphans(source.slice(0, openIdx), openIdx);
    const delimLen = openKind === "single" ? 1 : 2;
    const inner = source.slice(openIdx + delimLen).trim();
    if (!inner) {
      return { displayText: prefix, hasPendingMath: false };
    }
    if (/[\\^_{}=()A-Za-z0-9]/.test(inner) && inner.length <= 160) {
      const closed =
        openKind === "double" || openKind === "bracket" ? `$$${inner}$$` : `$${inner}$`;
      return { displayText: `${prefix}${closed}`, hasPendingMath: false };
    }
    return { displayText: `${prefix}${inner}`, hasPendingMath: false };
  }

  return { displayText: stripOrphans(source, source.length), hasPendingMath: false };
}
