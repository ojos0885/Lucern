/**
 * Utility functions for LaTeX processing
 *
 * remark-math only supports $...$ and $$...$$ delimiters by default.
 * Many LLMs output LaTeX using \(...\) and \[...\] delimiters.
 * This utility converts between formats.
 */

import { displayFenceLine, mapMarkdownProse } from "./markdown-fences";
import { repairCompactLatex } from "./latex-commands";
import { normalizeAtxHeadings } from "./markdown-display";
import { resolveDocumentEquationRefs } from "./math-equation-refs";
import {
  bufferStreamingInlineMath,
  hasBareAsciiMathTrigger,
  hasBareLatexTrigger,
  hasInlineMathCandidate,
  maskStreamingUnclosedMath,
  normalizeMathMarkup,
  wrapBareScriptMath,
} from "./latex-normalize";

/**
 * Detect Markdown/LaTeX math that needs the rich KaTeX renderer.
 *
 * Display-math and backslash delimiters are detected from their opening token
 * so streaming content switches to the rich renderer as early as possible.
 * Single-dollar math and bare LaTeX are judged by the same predicates
 * `normalizeMathMarkup` uses, so routing and rendering cannot disagree — a
 * mismatch here is what made a formula render in one message and print as
 * source in the next. Once a match exists, appending streamed text cannot make
 * it disappear, so the Simple -> Rich transition remains one-way.
 */
export function hasMarkdownMath(content: string): boolean {
  if (!content) return false;
  const value = String(content);

  if (/(^|[^\\])\$\$/.test(value)) return true;
  if (/\\\(|\\\[/.test(value)) return true;
  if (/\\(?:ce|pu|eqref)\{/.test(value)) return true;
  if (hasInlineMathCandidate(value)) return true;
  if (hasBareLatexTrigger(value)) return true;
  if (hasBareAsciiMathTrigger(value)) return true;
  // Route the first live expression through the same buffering path even
  // when no earlier formula has loaded the math renderer yet.
  if (value.includes("$") && bufferStreamingInlineMath(value) !== value) return true;
  return wrapBareScriptMath(value) !== value;
}

/**
 * Normalise a model's maths into the `$...$` / `$$...$$` remark-math parses.
 *
 * Kept as the historical name because it is the published entry point, but the
 * work now lives in `latex-normalize`: as well as `\(...\)` and `\[...\]` it
 * unwraps backticked formulas, wraps bare LaTeX, and escapes the dollar signs
 * that are not delimiters — all of it skipping fenced code and code spans.
 *
 * @param content - Raw model output
 * @returns Content whose maths remark-math will read as the writer meant
 */
export function convertLatexDelimiters(content: string): string {
  if (!content) return content;

  // Rewrites insert blank lines around promoted display math; collapse the
  // runs so a formula does not tear its paragraph in half. Fenced examples
  // are content, so their blank lines must survive the collapse.
  return mapMarkdownProse(normalizeMathMarkup(String(content)), (text) =>
    text.replace(/\n{3,}/g, "\n\n"),
  );
}

const LIKELY_LATEX_BLOCK_RE = /\\[A-Za-z]+|\\\\|[_^&]/;

function looksLikeLatexBlock(lines: string[]): boolean {
  const block = lines
    .map((line) => line.trim())
    .filter(Boolean)
    .join("\n");

  return block.length > 0 && LIKELY_LATEX_BLOCK_RE.test(block);
}

function countFences(line: string): number {
  return line.match(/\$\$/g)?.length ?? 0;
}

/**
 * The line that closes a display block opened above `start`: the next line
 * with a single `$$` at its end or before punctuation. A blank line or
 * another block opener means there is nothing to close.
 */
function findDisplayClose(lines: string[], start: number): number {
  for (let j = start; j < lines.length; j++) {
    const trimmed = lines[j].trim();
    if (!trimmed) return -1;
    const markers = displayFenceLine(trimmed);
    const fences = countFences(markers);
    if (fences === 0) continue;
    return fences === 1 && /\$\$(?:$|[ \t]*[，。！？；,.!?;])/.test(markers) ? j : -1;
  }
  return -1;
}

function normalizeEditorMdInlineMath(content: string): string {
  return mapMarkdownProse(content, normalizeEditorMdInlineMathInProse);
}

function normalizeEditorMdInlineMathInProse(content: string): string {
  const lines = content.split("\n");
  const result: string[] = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (trimmed === "$" && i + 1 < lines.length) {
      let endIdx = -1;
      for (let j = i + 1; j < lines.length; j++) {
        if (lines[j].trim() === "$") {
          endIdx = j;
          break;
        }
      }

      if (endIdx > i + 1 && looksLikeLatexBlock(lines.slice(i + 1, endIdx))) {
        result.push("$$");
        for (let j = i + 1; j < endIdx; j++) {
          result.push(lines[j]);
        }
        result.push("$$");
        i = endIdx;
        continue;
      }
    }

    // `$$` hugging a formula that spans several lines, e.g.
    // `$$a = b\\` / `c = d$$` (#1623). remark-math only reads a multi-line
    // display block with each fence on its own line, so move them there.
    const markers = displayFenceLine(line);
    const openAt = markers.indexOf("$$");
    if (openAt !== -1 && countFences(markers) === 1) {
      const endIdx = findDisplayClose(lines, i + 1);
      const prefix = line.slice(0, openAt).trimEnd();
      const closeAt = endIdx === -1 ? -1 : displayFenceLine(lines[endIdx]).lastIndexOf("$$");
      const suffix = endIdx === -1 ? "" : lines[endIdx].slice(closeAt + 2).trim();
      // A leading tab or form feed can be the prefix of a decoded TeX command.
      const first = repairCompactLatex(line.slice(openAt + 2)).trim();
      const last = endIdx === -1 ? "" : repairCompactLatex(lines[endIdx].slice(0, closeAt)).trim();
      if (endIdx !== -1 && (prefix || first || last || suffix)) {
        if (prefix) result.push(prefix);
        result.push("$$");
        if (first) result.push(first);
        for (let j = i + 1; j < endIdx; j++) {
          result.push(lines[j]);
        }
        if (last) result.push(last);
        result.push("$$");
        if (suffix) result.push(suffix);
        i = endIdx;
        continue;
      }
    }

    if (
      /^\$\$[\s\S]+\$\$$/.test(trimmed) &&
      (trimmed.match(/\$\$/g)?.length ?? 0) === 2
    ) {
      const inner = repairCompactLatex(trimmed.slice(2, -2)).trim();
      result.push(`$$\n${inner}\n$$`);
      continue;
    }

    // editor.md commonly uses $...$ for inline math, but never demote display-only
    // environments (`align`, `equation`, `gather`, `multline`, `flalign`, `eqnarray`),
    // `\tag`, or `\label`, and never rewrite inline code spans like `` `$$foo$$` ``.
    const codeSpans: string[] = [];
    const maskedLine = line.includes("`")
      ? line.replace(/(?<!`)(`+)(?!`)(?:(?!\1)[^\n])+?\1(?!`)/g, (m) => {
          const idx = codeSpans.push(m) - 1;
          return `\uE000EDCODE_${idx}\uE001`;
        })
      : line;
    const maskedMarkers = line === maskedLine ? markers : displayFenceLine(maskedLine);
    const rewritten = maskedLine.replace(/\$\$((?:\\.|[^$\\\n])+?)\$\$/g, (match, expr: string, offset: number) => {
      if (!maskedMarkers.startsWith("$$", offset)) return match;
      if (/\\begin\s*\{\s*(?:align|alignedat|alignat|equation|gather|multline|flalign|eqnarray)\*?\s*\}|\\(?:tag|label)\b/.test(expr)) {
        return match;
      }
      return `$${repairCompactLatex(expr).trim()}$`;
    });
    result.push(
      codeSpans.length > 0
        ? rewritten.replace(/\uE000EDCODE_(\d+)\uE001/g, (_m, idx) => codeSpans[Number(idx)] ?? "")
        : rewritten,
    );
  }

  return result.join("\n");
}

type HeadingEntry = {
  level: number;
  text: string;
  slug: string;
};

function slugifyHeading(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}_\s-]/gu, "")
    .replace(/\s+/g, "-");
}

function collectMarkdownHeadings(content: string): HeadingEntry[] {
  const headings: HeadingEntry[] = [];

  mapMarkdownProse(content, (prose) => {
    const lines = prose.split("\n");
    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i];
      const trimmed = line.trim();

      const atxMatch = /^(#{1,6})\s+(.+?)\s*$/.exec(line);
      if (atxMatch) {
        const text = atxMatch[2].replace(/\s+#+\s*$/, "").trim();
        const slug = slugifyHeading(text);
        if (slug) headings.push({ level: atxMatch[1].length, text, slug });
        continue;
      }

      const next = lines[i + 1]?.trim();
      if (!trimmed || !next) continue;

      if (/^=+$/.test(next)) {
        const slug = slugifyHeading(trimmed);
        if (slug) headings.push({ level: 1, text: trimmed, slug });
        i += 1;
        continue;
      }

      if (/^-+$/.test(next)) {
        const slug = slugifyHeading(trimmed);
        if (slug) headings.push({ level: 2, text: trimmed, slug });
        i += 1;
      }
    }
    return prose;
  });

  return headings;
}

function buildTableOfContents(headings: HeadingEntry[]): string {
  if (headings.length === 0) return "";

  return headings
    .map(({ level, text, slug }) => {
      const indent = "  ".repeat(Math.max(level - 1, 0));
      return `${indent}- [${text}](#${slug})`;
    })
    .join("\n");
}

function injectEditorMdTableOfContents(content: string): string {
  const headings = collectMarkdownHeadings(content);
  const replacement = headings.length === 0 ? "" : buildTableOfContents(headings);
  return mapMarkdownProse(content, (prose) =>
    prose.replace(/^\[TOCM?\]\s*$/gim, replacement),
  );
}

export function convertFlowFenceToMermaid(source: string): string | null {
  const lines = source
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

  if (lines.length === 0) return null;

  const nodeDefs: string[] = [];
  const edges: string[] = [];

  const renderNode = (id: string, type: string, label: string): string => {
    const safeLabel = label.replace(/\|/g, "\\|");
    switch (type) {
      case "start":
      case "end":
        return `${id}([${safeLabel}])`;
      case "condition":
        return `${id}{${safeLabel}}`;
      case "inputoutput":
        return `${id}[/${safeLabel}/]`;
      case "subroutine":
        return `${id}[[${safeLabel}]]`;
      case "database":
        return `${id}[(${safeLabel})]`;
      default:
        return `${id}[${safeLabel}]`;
    }
  };

  for (const line of lines) {
    const defMatch =
      /^([A-Za-z][\w-]*)(?:=>|=)(start|end|operation|condition|inputoutput|subroutine|database):\s*(.+)$/.exec(
        line,
      );

    if (defMatch) {
      const [, id, type, label] = defMatch;
      nodeDefs.push(`  ${renderNode(id, type, label)}`);
      continue;
    }

    if (!line.includes("->")) continue;

    const parts = line
      .split("->")
      .map((part) => part.trim())
      .filter(Boolean);
    for (let i = 0; i < parts.length - 1; i += 1) {
      const fromMatch = /^([A-Za-z][\w-]*)(?:\(([^)]+)\))?$/.exec(parts[i]);
      const toMatch = /^([A-Za-z][\w-]*)(?:\(([^)]+)\))?$/.exec(parts[i + 1]);
      if (!fromMatch || !toMatch) continue;

      const [, fromId, fromAnnotation] = fromMatch;
      const [, toId] = toMatch;
      // flowchart.js puts branch labels on the source side (`cond(yes)->x`);
      // pure layout hints (`op(right)->x`) are not labels.
      const branch = fromAnnotation?.split(",")[0]?.trim();
      const label =
        branch && !/^(left|right|top|bottom)$/i.test(branch)
          ? `|${branch}|`
          : "";
      edges.push(`  ${fromId} -->${label} ${toId}`);
    }
  }

  if (nodeDefs.length === 0 || edges.length === 0) return null;
  return ["flowchart TD", ...nodeDefs, ...edges].join("\n");
}

export function convertSequenceFenceToMermaid(source: string): string | null {
  const lines = source
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

  if (lines.length === 0) return null;

  const isSequenceDirective = (line: string): boolean => {
    return (
      /^Note\s+(left|right)\s+of\s+/i.test(line) ||
      /^participant\s+/i.test(line) ||
      /^(title|autonumber|activate|deactivate|loop|rect|opt|alt|par|critical|break|box|create|destroy)\b/i.test(
        line,
      ) ||
      /^([A-Za-z][\w.-]*)(?:-{1,2}>>?|--?>)([A-Za-z][\w.-]*)\s*:\s*.+$/.test(
        line,
      )
    );
  };

  const normalizedLines: string[] = [];
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];

    if (/^Note\s+(left|right)\s+of\s+/i.test(line)) {
      let combined = line;

      while (i + 1 < lines.length && !isSequenceDirective(lines[i + 1])) {
        combined += `\\n${lines[i + 1]}`;
        i += 1;
      }

      normalizedLines.push(combined);
      continue;
    }

    normalizedLines.push(line);
  }

  const converted = normalizedLines.map((line) => {
    if (/^Note\s+(left|right)\s+of\s+/i.test(line)) {
      return `  ${line.replace(/\\n/g, "<br/>")}`;
    }

    const messageMatch =
      /^([A-Za-z][\w.-]*)(-{1,2}>>?|--?>)([A-Za-z][\w.-]*)\s*:\s*(.+)$/.exec(
        line,
      );

    if (messageMatch) {
      const [, from, operator, to, message] = messageMatch;
      const arrow =
        operator === "--" || operator === "-->"
          ? "-->>"
          : operator === "->>" || operator === "-->>"
            ? operator
            : "->>";
      return `  ${from}${arrow}${to}: ${message}`;
    }

    return `  ${line}`;
  });

  return ["sequenceDiagram", ...converted].join("\n");
}

function convertEditorMdFences(content: string): string {
  return mapMarkdownProse(
    content,
    (prose) => prose,
    (block) => {
      const lines = block.split("\n");
      if (lines.length < 2) return block;
      const open = /^ {0,3}```(flow|seq|sequence)[ \t]*$/.exec(lines[0]);
      if (!open || !/^ {0,3}```[ \t]*$/.test(lines[lines.length - 1])) {
        return block;
      }
      const lang = open[1];
      const body = lines.slice(1, -1).join("\n");
      const converted =
        lang === "flow"
          ? convertFlowFenceToMermaid(body)
          : convertSequenceFenceToMermaid(body);
      if (!converted) return block;
      return `\`\`\`mermaid\n${converted}\n\`\`\``;
    },
  );
}

/**
 * Process content for ReactMarkdown rendering with proper LaTeX support
 * This is a convenience wrapper that applies all necessary transformations.
 *
 * @param content - The raw content to process
 * @returns Processed content ready for ReactMarkdown with remark-math
 */
export function processLatexContent(content: string): string {
  if (!content) return "";

  // Convert to string if not already
  const str = String(content);

  return normalizeMathMarkup(str);
}

export function processMarkdownContent(
  content: string,
  options?: { isStreaming?: boolean },
): string {
  if (!content) return "";

  let result = String(content);
  result = normalizeAtxHeadings(result);
  result = normalizeEditorMdInlineMath(result);
  result = convertEditorMdFences(result);
  result = injectEditorMdTableOfContents(result);
  result = resolveDocumentEquationRefs(result);
  if (options?.isStreaming) {
    result = maskStreamingUnclosedMath(result);
    result = bufferStreamingInlineMath(result);
  }
  result = normalizeMathMarkup(result);
  result = mapMarkdownProse(result, (text) => text.replace(/\n{3,}/g, "\n\n"));

  return result;
}
