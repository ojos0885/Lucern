const CAPSULE_BARE_LATEX_RE =
  /\\(?:xi|Xi|lambda|Lambda|sigma|Sigma|alpha|beta|gamma|Gamma|delta|Delta|theta|Theta|mu|pi|Pi|phi|Phi|psi|Psi|omega|Omega|epsilon|varepsilon|rho|tau|det|sqrt|frac|dfrac|tfrac|cfrac|binom|dbinom|tbinom|displaystyle|overset|underset|stackrel|sum|int|lim|log|exp|sin|cos|tan|operatorname|mathbb|mathcal|mathbf|mathrm|text|bar|hat|vec|tilde|cdot|times|mid|in|notin|subset|forall|exists|partial|nabla|approx|sim|le|leq|ge|geq|neq|to|rightarrow|infty)\b/;

function hasOddPrecedingBackslashes(text: string, idx: number): boolean {
  let count = 0;
  for (let i = idx - 1; i >= 0 && text[i] === "\\"; i -= 1) {
    count += 1;
  }
  return count % 2 === 1;
}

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
  // Mid-stream: hold `$0` / `$100` / `$1, 2` / `$30 mph` at chunk edge until disambiguated.
  if (
    isStreaming &&
    (!tail || /^[\d,.\s]+$/.test(tail) || /^\s+[A-Za-z]{1,6}$/.test(tail))
  ) {
    return "pending";
  }
  // Digit immediately followed by variable/math operator (`$2x$`, `$10^2$`, `$3+1$`) is math.
  if (tail && /^[A-Za-z\\^_{}=<>±×÷·+\-*/()[\]]/.test(tail)) return "no";
  // Whitespace followed by math operator while streaming (`$100` + ` + `) is math.
  if (isStreaming && tail && /^\s+[\\^_{}=<>±×÷·+\-*/]/.test(tail)) return "no";
  const lineEnd = tail.indexOf("\n");
  const sameLine = lineEnd === -1 ? tail : tail.slice(0, lineEnd);
  const nextDollar = sameLine.indexOf("$");
  if (nextDollar >= 0) {
    const inner = numMatch[1] + sameLine.slice(0, nextDollar);
    if (/[\\^_{}=<>±×÷·+\-*/]/.test(inner)) return "no";
    const afterClose = sameLine.slice(nextDollar + 1);
    if (inner.length <= 24 && /^[\dA-Za-z,.\s;:]+$/.test(inner)) {
      if (isStreaming && !afterClose) return "pending";
      if (!afterClose || /^[\s\u4e00-\u9fff.,;:!?，。；：！？)）\]】」》]/.test(afterClose)) {
        return "no";
      }
    }
  }
  return "yes";
}

function isCurrencyDollar(text: string, idx: number): boolean {
  return classifyCurrencyDollar(text, idx, false) === "yes";
}

/**
 * Normalize inline math delimiters in prerequisite concept capsules so KaTeX
 * always renders symbols cleanly and raw `$f(\xi)$` / `\(f(\xi)\)` strings never leak to the UI.
 */
export function normalizeConceptCapsuleMath(raw: string): string {
  let text = String(raw || "").trim();
  if (!text) return "";
  text = text.replace(
    /`\s*(\$\$?[^`\n]+?\$\$?|\\\([^`\n]+?\\\)|\\\[[^`\n]+?\\\])\s*`/g,
    "$1",
  );
  text = text.replace(/\\\(([\s\S]+?)\\\)/g, (_m, inner: string) => `$${inner.trim()}$`);
  text = text.replace(/\\\[([\s\S]+?)\\\]/g, (_m, inner: string) => `$${inner.trim()}$`);
  text = text.replace(/\$\$([\s\S]+?)\$\$/g, (_m, inner: string) => `$${inner.trim()}$`);
  text = text.replace(/(?<!\\)\$\s*([^$\n]+?)\s*(?<!\\)\$/g, (_m, inner: string) => {
    const trimmed = inner.trim();
    return trimmed ? `$${trimmed}$` : "";
  });
  if (!text.includes("$") && CAPSULE_BARE_LATEX_RE.test(text)) {
    text = text.replace(
      /((?:\\?[A-Za-z0-9_^{}()[\]=+\-*/.,|']+(?:\s*(?:=|≤|≥|<|>|\+|-)\s*\\?[A-Za-z0-9_^{}()[\]=+\-*/.,|']+)*)*\\[A-Za-z]+(?:\{[^}]*\})*(?:[A-Za-z0-9_^{}()[\]=+\-*/.,|']*)*)/g,
      (match) => `$${match.trim()}$`,
    );
  }
  if ((text.match(/(?<!\\)\$/g) ?? []).length % 2 === 1) {
    text = text.replace(/(?<!\\)\$/g, "");
  }
  return text;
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

function needsFractionParens(expr: string, position: "num" | "den"): boolean {
  const s = expr.trim();
  if (!s || isWrappedInOuterDelimiters(s)) return false;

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

  // 1. Flatten multi-row matrices/cases/aligned blocks into compact single-line notation.
  let s = tex.replace(
    /\\begin\s*\{((?:[pbBvV]|small)?matrix|cases|aligned|array)\}(?:\{[^}]*\})?([\s\S]*?)\\end\s*\{\1\}/g,
    (_m, env: string, body: string) => {
      const rows = body
        .split(/\\\\(?:\s*\[[^\]]*\])?/)
        .map((row) =>
          row
            .split(/(?<!\\)&/)
            .map((cell) => flattenTallTexForBreadcrumb(cell.trim(), depth + 1))
            .filter(Boolean)
            .join(", "),
        )
        .filter(Boolean);
      const joined = rows.join("; ");
      if (env === "pmatrix") return `(${joined})`;
      if (env === "vmatrix") return `|${joined}|`;
      if (env === "Vmatrix") return `\\|${joined}\\|`;
      if (env === "cases") return `\\{${joined}\\}`;
      return `[${joined}]`;
    },
  );

  // 2. Remove display-forcing / auto-scaling height macros that cause vertical clipping.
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

  // 3. Flatten stacked fractions (\dfrac, \frac, \tfrac, \cfrac), binomials, and overset/underset.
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
