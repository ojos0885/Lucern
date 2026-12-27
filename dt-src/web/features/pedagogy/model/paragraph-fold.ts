export interface ParagraphFoldResult {
  shouldFold: boolean;
  preview: string;
  remainder: string;
}

function countEffectiveBodyChars(markdown: string): number {
  const withoutFences = markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/~~~[\s\S]*?~~~/g, " ")
    .replace(/\$\$[\s\S]*?\$\$/g, " ")
    .replace(/`[^`\n]*`/g, " ")
    .replace(/\$(?!\s)([^\n$]+?)(?<!\s)\$/g, " ");
  return withoutFences.replace(/\s+/g, "").length;
}

function countUnescapedDisplayMathTokens(
  line: string,
  stripInlineCode: boolean,
): number {
  const source = stripInlineCode ? line.replace(/`[^`\n]*`/g, "") : line;
  let count = 0;
  let i = 0;
  while (i < source.length - 1) {
    if (source[i] === "\\") {
      i += 2;
      continue;
    }
    if (source[i] === "$" && source[i + 1] === "$") {
      count += 1;
      i += 2;
      continue;
    }
    i += 1;
  }
  return count;
}

function updateDetailsDepth(line: string, currentDepth: number): number {
  const withoutInlineCode = line.replace(/`[^`\n]*`/g, "");
  const opens = withoutInlineCode.match(/<details(?=\s|>|$)/gi)?.length ?? 0;
  const closes = withoutInlineCode.match(/<\/details\s*>/gi)?.length ?? 0;
  return Math.max(0, currentDepth + opens - closes);
}

function splitAtomicBlocks(markdown: string): string[] {
  const normalized = markdown.replace(/\r\n?/g, "\n");
  const lines = normalized.split("\n");
  const blocks: string[] = [];
  let current: string[] = [];

  let activeFence: { char: "`" | "~"; length: number } | null = null;
  let inDisplayMath = false;
  let inBracketMath = false;
  let latexEnvDepth = 0;
  let detailsDepth = 0;

  const updateLatexEnvDepth = (line: string, depth: number, stripInlineCode: boolean): number => {
    const src = stripInlineCode ? line.replace(/`[^`\n]*`/g, "") : line;
    const opens =
      src.match(
        /\\begin\s*\{\s*(?:align|aligned|alignedat|alignat|equation|gather|gathered|multline|flalign|eqnarray|cases|dcases|rcases|matrix|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|array|split)\*?\s*\}/g,
      )?.length ?? 0;
    const closes =
      src.match(
        /\\end\s*\{\s*(?:align|aligned|alignedat|alignat|equation|gather|gathered|multline|flalign|eqnarray|cases|dcases|rcases|matrix|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|array|split)\*?\s*\}/g,
      )?.length ?? 0;
    return Math.max(0, depth + opens - closes);
  };

  const countBracketMathDelta = (line: string, stripInlineCode: boolean): { opens: number; closes: number } => {
    const src = stripInlineCode ? line.replace(/`[^`\n]*`/g, "") : line;
    let opens = 0;
    let closes = 0;
    for (let i = 0; i < src.length - 1; i += 1) {
      if (src[i] === "\\") {
        if (src[i + 1] === "[") opens += 1;
        else if (src[i + 1] === "]") closes += 1;
        i += 1;
      }
    }
    return { opens, closes };
  };

  const flush = () => {
    const joined = current.join("\n").trim();
    if (joined.length > 0) {
      blocks.push(joined);
    }
    current = [];
  };

  for (const line of lines) {
    const trimmed = line.trim();

    if (activeFence) {
      current.push(line);
      const closeMatch = trimmed.match(/^(`{3,}|~{3,})\s*$/);
      if (
        closeMatch &&
        closeMatch[1][0] === activeFence.char &&
        closeMatch[1].length >= activeFence.length
      ) {
        activeFence = null;
      }
      continue;
    }

    if (inDisplayMath) {
      current.push(line);
      if (countUnescapedDisplayMathTokens(line, false) % 2 === 1) {
        inDisplayMath = false;
        detailsDepth = updateDetailsDepth(line, detailsDepth);
      }
      continue;
    }

    if (inBracketMath) {
      current.push(line);
      const { opens, closes } = countBracketMathDelta(line, false);
      if (closes > opens) {
        inBracketMath = false;
        detailsDepth = updateDetailsDepth(line, detailsDepth);
      }
      continue;
    }

    if (latexEnvDepth > 0) {
      current.push(line);
      latexEnvDepth = updateLatexEnvDepth(line, latexEnvDepth, false);
      if (latexEnvDepth === 0) {
        detailsDepth = updateDetailsDepth(line, detailsDepth);
      }
      continue;
    }

    const openFence = trimmed.match(/^(`{3,}|~{3,})/);
    if (openFence) {
      const char = openFence[1][0] as "`" | "~";
      const length = openFence[1].length;
      current.push(line);
      // Only enter multi-line fence mode if the fence does not close on the same line.
      const rest = trimmed.slice(length);
      const sameLineClose = new RegExp(`${char}{${length},}\\s*$`);
      if (!rest || !sameLineClose.test(rest)) {
        activeFence = { char, length };
      }
      continue;
    }

    const displayMathTokens = countUnescapedDisplayMathTokens(line, true);
    if (displayMathTokens > 0) {
      current.push(line);
      if (displayMathTokens % 2 === 1) {
        inDisplayMath = true;
      }
      detailsDepth = updateDetailsDepth(line, detailsDepth);
      continue;
    }

    const bracketDelta = countBracketMathDelta(line, true);
    if (bracketDelta.opens > bracketDelta.closes) {
      current.push(line);
      inBracketMath = true;
      detailsDepth = updateDetailsDepth(line, detailsDepth);
      continue;
    }

    const nextEnvDepth = updateLatexEnvDepth(line, latexEnvDepth, true);
    if (nextEnvDepth > 0) {
      current.push(line);
      latexEnvDepth = nextEnvDepth;
      detailsDepth = updateDetailsDepth(line, detailsDepth);
      continue;
    }

    detailsDepth = updateDetailsDepth(line, detailsDepth);

    if (trimmed.length === 0) {
      if (detailsDepth > 0) {
        current.push(line);
      } else {
        flush();
      }
      continue;
    }

    current.push(line);
  }

  flush();
  return blocks;
}

export function splitParagraphFold(
  markdown: string,
  thresholdChars = 520,
): ParagraphFoldResult {
  if (!markdown || !markdown.trim()) {
    return { shouldFold: false, preview: markdown, remainder: "" };
  }

  const totalEffectiveChars = countEffectiveBodyChars(markdown);
  if (totalEffectiveChars <= thresholdChars) {
    return { shouldFold: false, preview: markdown, remainder: "" };
  }

  const blocks = splitAtomicBlocks(markdown);
  if (blocks.length < 3) {
    return { shouldFold: false, preview: markdown, remainder: "" };
  }

  const targetPreviewChars = Math.max(160, Math.floor(thresholdChars * 0.55));
  let splitIndex = 1;
  let previewChars = countEffectiveBodyChars(blocks[0]);

  while (splitIndex < blocks.length - 1 && previewChars < targetPreviewChars) {
    previewChars += countEffectiveBodyChars(blocks[splitIndex]);
    splitIndex += 1;
  }

  const preview = blocks.slice(0, splitIndex).join("\n\n");
  const remainder = blocks.slice(splitIndex).join("\n\n");

  if (!preview || !remainder) {
    return { shouldFold: false, preview: markdown, remainder: "" };
  }

  return {
    shouldFold: true,
    preview,
    remainder,
  };
}

export interface StepwiseBlock {
  index: number;
  label: string;
  body: string;
  isAtomicMath: boolean;
}

export interface StepwiseSplitResult {
  shouldDiscloseStepwise: boolean;
  steps: StepwiseBlock[];
}

const STEPWISE_THINK_BLOCK_RE = /<think>[\s\S]*?(?:<\/think>|$)/gi;
const STEPWISE_INTERNAL_KC_RE =
  /\b(?:j|h|u)_(?:math|phys|chem|bio|calc|linalg|prob)\.u\d+(?:\.[a-z0-9_]+)+\b/gi;
const STEPWISE_STEP_HEAD_RE =
  /^\s*(?:(?:第\s*([1-9]\d?)\s*步|Step\s*([1-9]\d?)|([1-9]\d?)(?:\.(?!\d)\s+|[、)）]\s*)|[（(]([1-9]\d?)[)）]|([①②③④⑤⑥]))\s*[:：\-—]?\s*)(.+)$/i;
const STEPWISE_MD_HEADING_RE = /^\s*#{1,4}\s+(.+)$/;
const STEPWISE_DISPLAY_MATH_ONLY_RE =
  /^(?:\$\$[\s\S]+\$\$|\\\[[\s\S]+\\\]|\\begin\{[a-z*]+\}[\s\S]+\\end\{[a-z*]+\})$/;

export function stripInternalSurfaceLeakage(markdown: string): string {
  if (!markdown) return "";
  return markdown
    .replace(STEPWISE_THINK_BLOCK_RE, "")
    .replace(STEPWISE_INTERNAL_KC_RE, "")
    .replace(/[ \t]{2,}/g, " ")
    .trim();
}

function summarizeStepLabel(
  rawBody: string,
  index: number,
  lang: "zh" | "en",
): string {
  const firstLine = (rawBody.split(/\r?\n/)[0] ?? "").trim();
  const headingMatch = firstLine.match(STEPWISE_MD_HEADING_RE);
  const candidate = (headingMatch ? headingMatch[1] : firstLine)
    .replace(/^\s*[-*•>]+\s*/, "")
    .replace(/\*\*/g, "")
    .replace(/`([^`]+)`/g, "$1")
    .trim();

  const prefix = lang === "en" ? `Step ${index}` : `第 ${index} 步`;
  if (!candidate || candidate.startsWith("$$") || candidate.startsWith("\\[")) {
    return prefix;
  }
  const clean = candidate.replace(/\s+/g, " ");
  if (clean.length <= 40) return `${prefix} · ${clean}`;
  // Avoid cutting inside an inline `$...$` span when shortening step titles.
  let end = 40;
  const openDollars = (clean.slice(0, end).match(/(?<!\\)\$/g) ?? []).length;
  if (openDollars % 2 === 1) {
    const nextDollar = clean.indexOf("$", end);
    if (nextDollar !== -1 && nextDollar - end <= 20) {
      end = nextDollar + 1;
    } else {
      const lastDollar = clean.lastIndexOf("$", end - 1);
      if (lastDollar > 4) end = lastDollar;
    }
  }
  const sliced = clean.slice(0, end).trimEnd();
  return sliced ? `${prefix} · ${sliced}…` : prefix;
}

/** Short coaching turns often put the setup, warning and question in
 * one paragraph. Only split complete sentences outside inline math. */
function guidedSentences(text: string): string[] {
  if (text.length > 720 || /[\x60\n]|\\\(|[\[\]]\(/.test(text)) return [text];
  const result: string[] = [];
  let inMath = false;
  let start = 0;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "\\") {
      i++;
      continue;
    }
    if (text[i] === "$") inMath = !inMath;
    if (inMath) continue;
    if (/[。？！]/.test(text[i]) || (/[.!?]/.test(text[i]) && /\s/.test(text[i + 1] ?? ""))) {
      result.push(text.slice(start, i + 1).trim());
      start = i + 1;
    }
  }
  if (start < text.length) result.push(text.slice(start).trim());
  return !inMath && result.length >= 2 && result.every(part => part.length > 4) ? result : [text];
}

/**
 * Client-side stepwise splitter.
 * Preserves atomic math/code blocks while splitting multi-step derivations
 * or structured multi-section explanations into progressive steps (0 LLM cost).
 */
export function splitStepwiseBlocks(
  markdown: string,
  options?: { language?: string; maxSteps?: number; guided?: boolean },
): StepwiseSplitResult {
  const cleaned = stripInternalSurfaceLeakage(markdown || "");
  if (!cleaned) {
    return { shouldDiscloseStepwise: false, steps: [] };
  }

  const lang: "zh" | "en" = options?.language?.toLowerCase().startsWith("en")
    ? "en"
    : "zh";
  const maxSteps = Math.max(3, options?.maxSteps ?? 12);
  const atomicBlocks = splitAtomicBlocks(cleaned);
  if (atomicBlocks.length === 0) {
    return { shouldDiscloseStepwise: false, steps: [] };
  }

  // Expand blocks that contain multiple consecutive explicit numbered step lines
  // (only when the block does not open a code fence or display math environment).
  const expanded: string[] = [];
  for (const block of atomicBlocks) {
    const trimmed = block.trim();
    const hasFenceOrDisplay =
      trimmed.startsWith("```") ||
      trimmed.startsWith("~~~") ||
      trimmed.includes("$$") ||
      trimmed.includes("\\[") ||
      trimmed.includes("\\begin{");

    if (!hasFenceOrDisplay) {
      if (options?.guided && atomicBlocks.length === 1) {
        const sentences = guidedSentences(trimmed);
        if (sentences.length > 1) {
          expanded.push(...sentences);
          continue;
        }
      }
      const lines = trimmed.split(/\r?\n/);
      const stepStarts: number[] = [];
      lines.forEach((line, idx) => {
        if (STEPWISE_STEP_HEAD_RE.test(line)) {
          stepStarts.push(idx);
        }
      });
      if (stepStarts.length >= 2) {
        if (stepStarts[0] > 0) {
          const lead = lines.slice(0, stepStarts[0]).join("\n").trim();
          if (lead) expanded.push(lead);
        }
        for (let i = 0; i < stepStarts.length; i += 1) {
          const start = stepStarts[i];
          const end = i + 1 < stepStarts.length ? stepStarts[i + 1] : lines.length;
          const chunk = lines.slice(start, end).join("\n").trim();
          if (chunk) expanded.push(chunk);
        }
        continue;
      }
    }
    expanded.push(trimmed);
  }

  // Merge a bare heading or ultra-short lead-in with its following block so no step is empty chrome.
  const merged: string[] = [];
  for (let i = 0; i < expanded.length; i += 1) {
    const item = expanded[i];
    const isShortLead =
      i + 1 < expanded.length &&
      !STEPWISE_STEP_HEAD_RE.test(item) &&
      (STEPWISE_MD_HEADING_RE.test(item) ||
        (item.length <= 42 && /[:：]$/.test(item)));
    if (isShortLead) {
      expanded[i + 1] = `${item}\n\n${expanded[i + 1]}`;
      continue;
    }
    merged.push(item);
  }

  // Cap total steps cleanly by combining any tail beyond maxSteps into the final step.
  const capped =
    merged.length > maxSteps
      ? [...merged.slice(0, maxSteps - 1), merged.slice(maxSteps - 1).join("\n\n")]
      : merged;

  const steps: StepwiseBlock[] = capped.map((body, idx) => {
    const stepIndex = idx + 1;
    const isAtomicMath = STEPWISE_DISPLAY_MATH_ONLY_RE.test(body.trim());
    return {
      index: stepIndex,
      label: summarizeStepLabel(body, stepIndex, lang),
      body,
      isAtomicMath,
    };
  });

  const explicitStepCount = steps.filter((s) =>
    STEPWISE_STEP_HEAD_RE.test(s.body.split(/\r?\n/)[0] ?? ""),
  ).length;
  const headingCount = steps.filter((s) =>
    STEPWISE_MD_HEADING_RE.test(s.body.split(/\r?\n/)[0] ?? ""),
  ).length;
  const totalChars = countEffectiveBodyChars(cleaned);

  const shouldDiscloseStepwise =
    steps.length >= 3 &&
    (explicitStepCount >= 2 ||
      headingCount >= 2 ||
      totalChars >= 220 ||
      steps.some((s) => s.isAtomicMath || s.body.includes("$")));

  return {
    shouldDiscloseStepwise: shouldDiscloseStepwise || (options?.guided === true && steps.length >= 2),
    steps,
  };
}
