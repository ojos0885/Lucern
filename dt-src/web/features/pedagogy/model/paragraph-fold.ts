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
