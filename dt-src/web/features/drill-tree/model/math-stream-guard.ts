const CAPSULE_BARE_LATEX_RE =
  /\\(?:xi|Xi|lambda|Lambda|sigma|Sigma|alpha|beta|gamma|Gamma|delta|Delta|theta|Theta|mu|pi|Pi|phi|Phi|psi|Psi|omega|Omega|epsilon|varepsilon|rho|tau|det|sqrt|frac|sum|int|lim|log|exp|sin|cos|tan|operatorname|mathbb|mathcal|mathbf|mathrm|text|bar|hat|vec|tilde|cdot|times|mid|in|notin|subset|forall|exists|partial|nabla|approx|sim|le|leq|ge|geq|neq|to|rightarrow|infty)\b/;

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
  // Mid-stream: hold `$0` / `$100` at chunk edge until next token disambiguates math vs currency.
  if (isStreaming && (!tail || /^[\d,.\s]+$/.test(tail))) return "pending";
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
