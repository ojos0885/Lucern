/**
 * Deterministic, zero-LLM-cost milestone extractor for live reasoning chains.
 *
 * Distills long `<think>...</think>` or provider `thinking` streams into a
 * minimalist 2–5 item checklist of stage goals & key checkpoints so learners
 * can track reasoning progress at a glance without walls of raw scratchpad prose.
 */

export type ReasoningMilestoneStatus = "done" | "in_progress";

export interface ReasoningMilestone {
  id: string;
  label: string;
  status: ReasoningMilestoneStatus;
  kind?: "tool" | "think";
  durationLabel?: string;
}

export interface ExtractMilestonesOptions {
  /** True once the reasoning block or turn has finished streaming. */
  closed: boolean;
  /** Maximum milestones shown concurrently (default 5). */
  maxItems?: number;
  /** Optional UI locale ("zh" | "en") for tool trace milestone labels. */
  language?: string;
}

export interface TraceMilestoneEventLike {
  type?: string;
  tool?: string;
  name?: string;
  content?: string;
  timestamp?: number;
  metadata?: Record<string, unknown> | null;
}

const HEADING_RE = /^\s{0,3}#{1,4}\s+(.+?)\s*#*$/;
const BOLD_LEAD_RE =
  /^\s*(?:[-*•]\s*)?(?:\d+[.)、]\s*)?\*\*([^*\n]{3,72})\*\*(?:\s*[:：—–-]|$)/;
const NUMBERED_STEP_RE =
  /^\s*(?:(?:Step|Phase|Stage|Part)\s*\d+\s*[:.)\-—]?\s*|第[一二三四五六七八九十\d]+[步阶段点条项][：:、.\s-]*|\d{1,2}[.)、]\s+)(.+)$/i;

const DISCOURSE_LEAD_RE =
  /^(?:首先|第一步|先来|先看|接下来|然后|再来看|其次|进一步|下面|现在|最后|综上|总结|核对|验证|检查|需要注意|关键在于|另(?:外|一方面)|但是|不过|等等|Wait|First|Next|Now|Then|Second|Third|Finally|Let'?s|I need to|I should|I will|We need to|Check|Verify|Review|Analyze|Compare|Calculate|Derive|Identify|Inspect|Confirm|Summarize)/i;

const STRIP_FILLER_PREFIX_RE =
  /^(?:(?:好的|嗯|那么|所以|首先|其次|接下来|然后|再来看|下面|现在|最后|先|再|另外|不过|但是|等等|让我(?:们)?|我(?:们)?(?:先|需要|要|来|可以|应该)|Okay|Ok|Well|So|Now|First|Second|Third|Next|Then|Finally|Wait|Hmm|Let'?s|I\s+(?:need|should|will|can|'ll)\s+(?:to\s+)?|We\s+(?:need|should|will|can)\s+(?:to\s+)?)[,，、:：\s]*)+/i;

// Filter out internal prompt-echo / language-meta chatter that adds zero value to learners.
const META_CHATTER_RE =
  /^(?:回答中文|用中文回答|使用中文|用英文回答|遵守护栏|遵循护栏|严格遵守|不要泄露|不能泄露|首轮不能|不能直接给|respond in (?:chinese|english)|follow the (?:guardrail|instructions|rubric|rules)|must not spoil)/i;

const PURE_MATH_OR_PUNCT_RE = /^[\d\s+\-*/=<>^_{}()[\]\\|.,:;!?$%'"`~·—–]+$/;

function cleanRawClause(raw: string): string {
  let s = raw
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/\$\$([^$]+)\$\$/g, " ")
    .replace(/\$([^$]+)\$/g, "$1")
    .replace(/\\(?:frac|sqrt|int|sum|cdot|times|left|right|text|mathrm)\b/g, " ")
    .replace(/^\s*[-*•>]\s*/, "")
    .replace(/\s+/g, " ")
    .trim();

  // Keep only the leading clause before sentence terminators or colon explanation.
  const clauseBreak = s.search(/[。！？；!?;]\s*|\.\s+|\n/);
  if (clauseBreak >= 4) {
    s = s.slice(0, clauseBreak).trim();
  }

  // Strip conversational throat-clearing prefixes.
  const stripped = s.replace(STRIP_FILLER_PREFIX_RE, "").trim();
  if (stripped.length >= 4) {
    s = stripped;
  }

  // Trim trailing dangling punctuation.
  s = s.replace(/[：:,，、—–\-]+$/, "").trim();
  return s;
}

function isUsefulMilestone(label: string): boolean {
  if (!label) return false;
  const cjkCount = (label.match(/[\u4e00-\u9fff]/g) ?? []).length;
  const minLen = cjkCount >= 2 ? 4 : 8;
  if (label.length < minLen) return false;
  if (PURE_MATH_OR_PUNCT_RE.test(label)) return false;
  if (META_CHATTER_RE.test(label)) return false;
  return true;
}

function formatMilestoneLabel(label: string): string {
  const cjkCount = (label.match(/[\u4e00-\u9fff]/g) ?? []).length;
  const limit = cjkCount >= 4 ? 26 : 56;
  if (label.length <= limit) return label;
  const cut = label.slice(0, limit);
  // Avoid cutting mid-English-word when Latin-dominant.
  if (cjkCount < 4) {
    const lastSpace = cut.lastIndexOf(" ");
    if (lastSpace >= Math.floor(limit * 0.6)) {
      return `${cut.slice(0, lastSpace).trim()}…`;
    }
  }
  return `${cut.trim()}…`;
}

function normalizedKey(label: string): string {
  return label
    .toLowerCase()
    .replace(/[\s\p{P}\p{S}]+/gu, "")
    .slice(0, 18);
}

function isNearDuplicate(existing: string[], candidate: string): boolean {
  const candKey = normalizedKey(candidate);
  if (!candKey) return true;
  for (const item of existing) {
    const prevKey = normalizedKey(item);
    if (!prevKey) continue;
    if (prevKey === candKey) return true;
    if (
      prevKey.length >= 6 &&
      candKey.length >= 6 &&
      (prevKey.startsWith(candKey.slice(0, 8)) || candKey.startsWith(prevKey.slice(0, 8)))
    ) {
      return true;
    }
  }
  return false;
}

function collectStructuredCandidates(text: string): string[] {
  const results: string[] = [];
  const lines = text.split(/\r?\n/);
  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) continue;

    let match = HEADING_RE.exec(line);
    if (match) {
      const cleaned = cleanRawClause(match[1]);
      if (isUsefulMilestone(cleaned)) results.push(formatMilestoneLabel(cleaned));
      continue;
    }

    match = BOLD_LEAD_RE.exec(line);
    if (match) {
      const cleaned = cleanRawClause(match[1]);
      if (isUsefulMilestone(cleaned)) results.push(formatMilestoneLabel(cleaned));
      continue;
    }

    match = NUMBERED_STEP_RE.exec(line);
    if (match) {
      const cleaned = cleanRawClause(match[1]);
      if (isUsefulMilestone(cleaned)) results.push(formatMilestoneLabel(cleaned));
      continue;
    }
  }
  return results;
}

function collectParagraphCandidates(text: string): string[] {
  const results: string[] = [];
  const paragraphs = text
    .split(/\r?\n\s*\r?\n+/)
    .map((p) => p.trim())
    .filter(Boolean);

  if (paragraphs.length >= 2) {
    for (const para of paragraphs) {
      const firstLine = para.split(/\r?\n/)[0]?.trim() ?? "";
      const bold = BOLD_LEAD_RE.exec(firstLine);
      const source = bold ? bold[1] : firstLine;
      const cleaned = cleanRawClause(source);
      if (isUsefulMilestone(cleaned)) {
        results.push(formatMilestoneLabel(cleaned));
      }
    }
    return results;
  }

  // Single-paragraph long thought stream: split on clear discourse transitions.
  const single = paragraphs[0] ?? "";
  if (single.length < 90) return [];
  const sentences = single
    .split(/(?<=[。！？；!?])\s*|\.\s+(?=[A-Z])/)
    .map((s) => s.trim())
    .filter(Boolean);
  for (const sent of sentences) {
    if (!DISCOURSE_LEAD_RE.test(sent)) continue;
    const cleaned = cleanRawClause(sent);
    if (isUsefulMilestone(cleaned)) {
      results.push(formatMilestoneLabel(cleaned));
    }
  }
  return results;
}

/**
 * Extract compact, live-updating stage milestones from raw model reasoning text.
 *
 * Returns an empty array for short unstructured fragments so simple 1-line
 * scratchpads stay collapsed without echoing raw text verbatim.
 */
export function extractReasoningMilestones(
  rawReasoning: string,
  options: ExtractMilestonesOptions,
): ReasoningMilestone[] {
  const trimmed = (rawReasoning ?? "").trim();
  if (!trimmed) return [];

  const maxItems = Math.max(2, Math.min(8, options.maxItems ?? 5));
  const structured = collectStructuredCandidates(trimmed);
  const rawList =
    structured.length >= 2
      ? structured
      : structured.length === 1 && trimmed.length >= 48
        ? structured
        : collectParagraphCandidates(trimmed);

  // Deduplicate while preserving chronological order.
  const deduped: string[] = [];
  for (const item of rawList) {
    if (!isNearDuplicate(deduped, item)) {
      deduped.push(item);
    }
  }

  if (deduped.length === 0) return [];
  // Require either explicit structural cue or >= 2 distinct stages.
  if (structured.length === 0 && deduped.length < 2) return [];

  // Keep the opening anchor + latest active stages when reasoning grows very long.
  const compact =
    deduped.length > maxItems
      ? [deduped[0], ...deduped.slice(-(maxItems - 1))]
      : deduped;

  return compact.map((label, idx) => ({
    id: `ms-${idx}-${normalizedKey(label).slice(0, 8)}`,
    label,
    kind: "think" as const,
    status:
      options.closed || idx < compact.length - 1 ? "done" : "in_progress",
  }));
}

function formatDurationSeconds(ms: number): string | undefined {
  if (!Number.isFinite(ms) || ms < 80) return undefined;
  const sec = ms / 1000;
  return sec < 10 ? `${sec.toFixed(1)}s` : `${Math.round(sec)}s`;
}

const TRACE_TOOL_LABELS = {
  zh: {
    readPagePrefix: "精读教材第 ",
    readPageSuffix: " 页原文",
    readGeneric: "精读当前教材原文",
    searchMaterial: "检索教材定位关键页码",
    outline: "扫描教材目录结构",
    rag: "检索知识库相关证据",
    vision: "视觉识别页面公式与图表",
    sympy: "符号计算与数值验算",
    web: "检索外部文献与引文来源",
    symbol: "核对全卷数学符号定义表",
    fallbackPrefix: "调用工具 · ",
  },
  en: {
    readPagePrefix: "Read source page ",
    readPageSuffix: "",
    readGeneric: "Read source passage",
    searchMaterial: "Search material for grounded pages",
    outline: "Inspect document outline",
    rag: "Retrieve knowledge-base evidence",
    vision: "Run visual formula OCR",
    sympy: "Verify math / code symbolically",
    web: "Search literature & citations",
    symbol: "Cross-check symbol glossary",
    fallbackPrefix: "Tool · ",
  },
} as const;

function labelForTraceTool(
  toolName: string,
  meta: Record<string, unknown> | null | undefined,
  locale: "zh" | "en",
): string {
  const copy = TRACE_TOOL_LABELS[locale];
  const key = toolName.toLowerCase();
  const page =
    (typeof meta?.locator === "number" || typeof meta?.locator === "string"
      ? String(meta.locator)
      : typeof meta?.locators === "string"
        ? meta.locators
        : typeof meta?.page === "number"
          ? String(meta.page)
          : "") || "";

  if (key.includes("read_material")) {
    return page ? `${copy.readPagePrefix}${page}${copy.readPageSuffix}` : copy.readGeneric;
  }
  if (key.includes("search_material")) return copy.searchMaterial;
  if (key.includes("material_outline")) return copy.outline;
  if (key.includes("rag") || key.includes("knowledge") || key.includes("kb")) return copy.rag;
  if (key.includes("vision") || key.includes("ocr")) return copy.vision;
  if (key.includes("sympy") || key.includes("math") || key.includes("code") || key.includes("python")) {
    return copy.sympy;
  }
  if (key.includes("web") || key.includes("paper") || key.includes("arxiv") || key.includes("citation")) {
    return copy.web;
  }
  if (key.includes("symbol")) return copy.symbol;
  return `${copy.fallbackPrefix}${toolName}`;
}

/**
 * Reasoning Milestone Rail v2:
 * Fuses real backend tool/stage trace events with `<think>` reasoning milestones
 * deduplicated in chronological order, attaching subtle elapsed durations.
 */
export function extractTraceAndReasoningMilestones(
  events: readonly TraceMilestoneEventLike[],
  rawReasoning: string,
  options: ExtractMilestonesOptions,
): ReasoningMilestone[] {
  const locale: "zh" | "en" = (options.language ?? "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const maxItems = Math.max(2, Math.min(8, options.maxItems ?? 5));

  const toolItems: ReasoningMilestone[] = [];
  const openStartByTool = new Map<string, { idx: number; ts?: number }>();

  for (let i = 0; i < events.length; i += 1) {
    const ev = events[i];
    if (!ev) continue;
    const evType = String(ev.type || "").toLowerCase();
    const meta = (ev.metadata ?? null) as Record<string, unknown> | null;
    const toolName = String(
      ev.tool || ev.name || meta?.tool || meta?.tool_name || "",
    ).trim();

    if ((evType === "tool_call" || evType === "tool_start" || evType === "step_start") && toolName) {
      const label = labelForTraceTool(toolName, meta, locale);
      if (!isNearDuplicate(toolItems.map((m) => m.label), label)) {
        const idx = toolItems.length;
        toolItems.push({
          id: `tool-${idx}-${normalizedKey(label).slice(0, 8)}`,
          label,
          kind: "tool",
          status: options.closed ? "done" : "in_progress",
        });
        openStartByTool.set(toolName, { idx, ts: ev.timestamp });
      }
    } else if ((evType === "tool_result" || evType === "tool_end" || evType === "step_end") && toolName) {
      const started = openStartByTool.get(toolName);
      if (started !== undefined) {
        const entry = toolItems[started.idx];
        if (entry) {
          entry.status = "done";
          const explicitMs =
            typeof meta?.duration_ms === "number"
              ? meta.duration_ms
              : typeof ev.timestamp === "number" && typeof started.ts === "number"
                ? (ev.timestamp - started.ts) * (ev.timestamp < 1e11 ? 1000 : 1)
                : NaN;
          entry.durationLabel = formatDurationSeconds(explicitMs);
        }
        openStartByTool.delete(toolName);
      }
    }
  }

  const thinkItems = extractReasoningMilestones(rawReasoning, options);
  const merged: ReasoningMilestone[] = [];
  const seenLabels: string[] = [];

  for (const item of [...toolItems, ...thinkItems]) {
    if (!isNearDuplicate(seenLabels, item.label)) {
      seenLabels.push(item.label);
      merged.push({ ...item });
    }
  }

  if (merged.length === 0) return [];
  const compact =
    merged.length > maxItems
      ? [merged[0], ...merged.slice(-(maxItems - 1))]
      : merged;

  return compact.map((item, idx) => ({
    ...item,
    status: options.closed || idx < compact.length - 1 ? "done" : item.status,
  }));
}
