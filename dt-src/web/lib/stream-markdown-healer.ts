/**
 * Streamdown-inspired trailing inline & table healer for active LLM SSE streams.
 *
 * Complementary to `stabilizeStreamingMarkdown` (which handles fenced code and
 * display math `$$` / `\[`). Only invoked while `isStreaming === true`, so
 * completed answers remain 100% verbatim.
 */

function insideOpenCodeFence(content: string): boolean {
  let openMarker = "";
  let openLen = 0;
  for (const line of content.split("\n")) {
    const match = /^\s{0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    if (!match) continue;
    const marker = match[1][0];
    const len = match[1].length;
    const rest = match[2].trim();
    if (!openMarker) {
      openMarker = marker;
      openLen = len;
    } else if (marker === openMarker && len >= openLen && rest === "") {
      openMarker = "";
      openLen = 0;
    }
  }
  return Boolean(openMarker);
}

function hasBalancedBraces(expr: string): boolean {
  let depth = 0;
  for (let i = 0; i < expr.length; i += 1) {
    if (expr[i] === "\\") {
      i += 1;
      continue;
    }
    if (expr[i] === "{") depth += 1;
    else if (expr[i] === "}") {
      depth -= 1;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

function isSafeToCloseMathFragment(expr: string): boolean {
  const trimmed = expr.trimEnd();
  if (!trimmed) return false;
  if (!hasBalancedBraces(trimmed)) return false;
  // Never close mid-token: trailing `\`, `^`, or `_` causes immediate KaTeX parse errors.
  if (/(?:\\|\^|_)$/.test(trimmed)) return false;
  const leftCount = (trimmed.match(/\\left(?![A-Za-z])/g) ?? []).length;
  const rightCount = (trimmed.match(/\\right(?![A-Za-z])/g) ?? []).length;
  if (leftCount !== rightCount) return false;
  const beginCount = (trimmed.match(/\\begin\s*\{/g) ?? []).length;
  const endCount = (trimmed.match(/\\end\s*\{/g) ?? []).length;
  if (beginCount !== endCount) return false;
  return true;
}

function healInline(text: string): string {
  const stack: { marker: string; close: string; start: number }[] = [];
  const tokens = /\\\(|\\\)|\\.|\x60+|\$+|\*+|!?\[[^\]\n]+\]\([^()\s]*$/g;
  for (const match of text.matchAll(tokens)) {
    let token = match[0];
    const start = match.index!;
    const top = stack[stack.length - 1];
    if (token === "\\)" && top?.marker === "\\(") {
      stack.pop();
      continue;
    }
    if (token === "\\(") {
      if (top?.marker[0] === "`" || top?.marker === "$" || top?.marker === "\\(") continue;
      const rest = text.slice(start + 2);
      if (rest && !/^\s*$/.test(rest)) {
        stack.push({ marker: "\\(", close: "\\)", start });
      }
      continue;
    }
    if (token.startsWith("\\")) continue;
    if (top?.marker === token && token[0] !== "*") {
      stack.pop();
      continue;
    }
    if (top?.marker[0] === "`" || top?.marker === "$" || top?.marker === "\\(") continue;
    if (token[0] === "*" && start > 0 && /\S/.test(text[start - 1])) {
      // A single "***" run can close a nested italic and bold span.
      while (stack.length) {
        const opener = stack[stack.length - 1].marker;
        if (opener[0] !== "*" || opener.length > token.length) break;
        token = token.slice(opener.length);
        stack.pop();
      }
      if (!token) continue;
    }
    if (token.includes("](")) {
      text = text.slice(0, start) + token.slice(token.indexOf("[") + 1, token.indexOf("]("));
      break;
    }
    const rest = text.slice(start + match[0].length);
    if (!rest || /^\s/.test(rest)) continue;
    if (token === "$" && /^\d+(?:[.,]\d+)?(?:\s|$)/.test(rest)) continue;
    if (token[0] === "`" || token === "$" || token === "*" || token === "**" || token === "***") {
      stack.push({ marker: token, close: token, start });
    }
  }
  for (const { marker, close, start } of stack.reverse()) {
    if (
      (marker === "$" || marker === "\\(") &&
      !isSafeToCloseMathFragment(text.slice(start + marker.length))
    ) {
      break;
    }
    text += close;
  }
  return text;
}

/** Heal only the active line. A synthetic cell boundary must follow inline closers. */
export function healStreamingTailMarkdown(content: string): string {
  if (!content || insideOpenCodeFence(content)) return content;
  const lines = content.split("\n");
  const last = lines.length - 1;
  const tail = lines[last];
  if (!tail.trim() || FENCE_OR_DISPLAY.test(tail)) return content;

  const tableRow = /^\s*\|/.test(tail) && /^\s*\|/.test(lines[last - 1] ?? "");
  if (tableRow && /^\s*\|[\s:|-]+$/.test(tail)) {
    const columns = lines[last - 1].trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).length;
    const cells = tail.trim().replace(/^\||\|$/g, "").split("|").map(cell => cell.trim());
    while (cells.length < columns) cells.push("");
    lines[last] = "| " + cells.map(cell => cell.replace(/-+|(?=^$)/, "---")).join(" | ") + " |";
  } else {
    // Apply the inline stack to the active cell, not the previous cells or
    // the delimiter after it. Escaped pipes are part of the cell text.
    if (tableRow) {
      const closing = /(?<!\\)\|\s*$/.exec(tail);
      const row = closing ? tail.slice(0, closing.index) : tail;
      const separator = Array.from(row.matchAll(/(?<!\\)\|/g)).at(-1)?.index ?? -1;
      const cell = row.slice(separator + 1);
      lines[last] = row.slice(0, separator + 1) + healInline(cell.trimEnd()) +
        (closing ? cell.slice(cell.trimEnd().length) + closing[0] : " |");
    } else {
      lines[last] = healInline(tail);
    }
  }
  return lines.join("\n");
}

const FENCE_OR_DISPLAY = /^\s*(?:`{3,}|~{3,}|\$\$)\s*$/;
