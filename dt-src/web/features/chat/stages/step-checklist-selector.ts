import type { StreamEvent } from "@/features/chat/model/protocol";
import type {
  TaskStepItem,
  TaskStepStatus,
} from "@/components/activity/StepChecklist";
import type { ComposerPetActivityPhase } from "@/lib/composer-pet";

export interface StageStepTiming {
  name: string;
  startedAt: number;
  endedAt: number | null;
}

export type StageStep = StageStepTiming;

/**
 * Fold a turn's event log into an ordered stage list.
 */
export function buildStageSteps(events: StreamEvent[] | undefined): StageStep[] {
  const steps: StageStep[] = [];
  for (const event of events ?? []) {
    if (event.type !== "stage_start" && event.type !== "stage_end") continue;
    const stamp = Number(event.timestamp) * 1000;
    if (!Number.isFinite(stamp)) continue;
    if (event.type === "stage_start") {
      steps.push({ name: event.stage || "", startedAt: stamp, endedAt: null });
      continue;
    }
    for (let i = steps.length - 1; i >= 0; i -= 1) {
      const step = steps[i];
      if (step.endedAt !== null) continue;
      if (event.stage && step.name && step.name !== event.stage) continue;
      step.endedAt = stamp;
      break;
    }
  }
  return steps;
}

const VALID_STATUSES = new Set<TaskStepStatus>([
  "pending",
  "in_progress",
  "done",
  "paused",
  "waiting_approval",
  "failed",
  "skipped",
]);

/**
 * Deterministic stage pipelines whose upcoming sequence is genuinely known
 * ahead of time (never fabricated for open-ended single-step chat).
 */
const KNOWN_PIPELINE_SEQUENCES: readonly (readonly string[])[] = [
  ["rephrasing", "decomposing", "researching", "reporting"],
  ["decomposing", "researching", "reporting"],
  ["ideation", "generation", "reviewing"],
  ["concept_analysis", "concept_design", "code_generation", "render_output"],
  ["retrieval", "exploring", "responding"],
  ["retrieving", "script_writing", "voice_generation", "publishing"],
];

const STAGE_LABELS_ZH: Record<string, string> = {
  exploring: "翻阅教材与笔记",
  context_exploration: "查阅当前语境",
  summarize_context: "梳理前文脉络",
  responding: "理清讲解思路",
  writing: "正在书写讲解",
  retrieval: "查找原书对应段落",
  retrieving: "整理学习资料与引文",
  script_writing: "编写双人讲解脚本",
  voice_generation: "逐句合成音频",
  publishing: "对齐字幕时间戳并发布",
  rephrasing: "理清检索方向",
  decomposing: "拆解研究子主题",
  researching: "多源深度检索与核验",
  reporting: "综合撰写报告",
  analyzing: "分析题目与考点",
  generating: "组织讲解内容",
  reviewing: "核对公式与页码依据",
  ideation: "构思题目与考点",
  generation: "编写题目与解析",
  concept_analysis: "拆解核心概念",
  concept_design: "构思交互图示",
  code_generation: "绘制交互图解",
  code_retry: "微调画布细节",
  render_output: "铺好交互画布",
  summary: "整理本段小结",
  solving: "分步推演求解",
  planning: "梳理讲解步骤",
  reflecting: "复核推导严谨性",
};

const STAGE_LABELS_EN: Record<string, string> = {
  exploring: "Reading notes & context",
  context_exploration: "Checking context",
  summarize_context: "Summarizing context",
  responding: "Organizing explanation",
  writing: "Writing explanation",
  retrieval: "Finding textbook passages",
  retrieving: "Gathering sources & citations",
  script_writing: "Writing grounded script",
  voice_generation: "Synthesizing audio lines",
  publishing: "Aligning timestamps & publishing",
  analyzing: "Analyzing question & concepts",
  generating: "Drafting response",
  reviewing: "Checking formulas & citations",
  concept_analysis: "Analyzing core concept",
  concept_design: "Designing visual diagram",
  code_generation: "Drawing interactive diagram",
  code_retry: "Refining diagram details",
  render_output: "Preparing interactive canvas",
  summary: "Summarizing takeaways",
  solving: "Working through steps",
  planning: "Planning steps",
  reflecting: "Reviewing reasoning",
};

export function labelForStage(name: string, zh: boolean): string {
  if (!name) return "";
  if (zh && STAGE_LABELS_ZH[name]) return STAGE_LABELS_ZH[name];
  if (!zh && STAGE_LABELS_EN[name]) return STAGE_LABELS_EN[name];
  return name.replace(/_/g, " ");
}

export function formatStepDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return "";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  const seconds = ms / 1000;
  return seconds < 10 ? `${seconds.toFixed(1)}s` : `${Math.round(seconds)}s`;
}

/**
 * Calm anti-anxiety live duration formatter: hides rapid <3s stopwatch ticks
 * and renders steady whole seconds once a step takes noticeable time.
 */
export function formatGentleDuration(
  ms: number,
  options?: { hideUnderMs?: number; wholeSeconds?: boolean },
): string {
  if (!Number.isFinite(ms) || ms < 0) return "";
  const hideUnderMs = options?.hideUnderMs ?? 3000;
  if (ms < hideUnderMs) return "";
  if (options?.wholeSeconds !== false) {
    return `${Math.max(1, Math.round(ms / 1000))}s`;
  }
  return formatStepDuration(ms);
}

const LONG_WAIT_HINTS_ZH: Record<string, string> = {
  autonomyReading: "内容较丰富还需片刻，你可以先翻阅左侧教材，答好后会自动落在这儿",
  autonomyGeneral: "推演或绘图内容较多，还需片刻；你也可以随时点击停止",
  drawing: "交互画布元素较多，正在用心绘制细节…",
  reading: "正在仔细对照教材上下文与页码…",
  verifying: "正在逐项核对公式推导与原文依据…",
  thinking: "问题较深，正在仔细推演每一步…",
};

const LONG_WAIT_HINTS_EN: Record<string, string> = {
  autonomyReading: "Taking a little longer — feel free to browse the textbook on the left while this finishes.",
  autonomyGeneral: "Working through rich details — taking a bit longer, and you can stop anytime.",
  drawing: "Crafting interactive diagram details…",
  reading: "Carefully matching textbook context and pages…",
  verifying: "Double-checking derivations and source citations…",
  thinking: "Thinking carefully through each step…",
};

/**
 * Honest, phase-aware reassurance shown only when a step genuinely takes >10s.
 * Never fabricates percentages or fake sub-steps.
 */
export function resolveLongWaitHint({
  phase,
  elapsedMs,
  zh,
  inReadingWorkspace = false,
}: {
  phase: ComposerPetActivityPhase;
  elapsedMs: number;
  zh: boolean;
  inReadingWorkspace?: boolean;
}): string | null {
  if (!Number.isFinite(elapsedMs) || elapsedMs < 10_000) return null;
  const table = zh ? LONG_WAIT_HINTS_ZH : LONG_WAIT_HINTS_EN;

  if (elapsedMs >= 25_000) {
    return inReadingWorkspace ? table.autonomyReading : table.autonomyGeneral;
  }

  if (phase === "drawing") return table.drawing;
  if (phase === "reading") return table.reading;
  if (phase === "verifying") return table.verifying;
  return table.thinking;
}

function classifyToolName(rawName: string): ComposerPetActivityPhase {
  const lower = rawName.toLowerCase();
  if (
    lower.includes("visual") ||
    lower.includes("diagram") ||
    lower.includes("manim") ||
    lower.includes("plot") ||
    lower.includes("chart")
  ) {
    return "drawing";
  }
  if (
    lower.includes("read") ||
    lower.includes("material") ||
    lower.includes("rag") ||
    lower.includes("retriev") ||
    lower.includes("search") ||
    lower.includes("page") ||
    lower.includes("book") ||
    lower.includes("note") ||
    lower.includes("kb")
  ) {
    return "reading";
  }
  if (
    lower.includes("verify") ||
    lower.includes("sympy") ||
    lower.includes("python") ||
    lower.includes("calc") ||
    lower.includes("audit") ||
    lower.includes("check") ||
    lower.includes("grade")
  ) {
    return "verifying";
  }
  return "thinking";
}

function classifyStageName(rawStage: string): ComposerPetActivityPhase {
  const lower = rawStage.toLowerCase();
  if (
    lower === "concept_design" ||
    lower === "code_generation" ||
    lower === "code_retry" ||
    lower === "render_output"
  ) {
    return "drawing";
  }
  if (
    lower === "exploring" ||
    lower === "context_exploration" ||
    lower === "retrieval" ||
    lower === "retrieving" ||
    lower === "researching" ||
    lower === "rephrasing"
  ) {
    return "reading";
  }
  if (lower === "reviewing" || lower === "reflecting") {
    return "verifying";
  }
  return "thinking";
}

/**
 * Derive a single semantic activity phase from the turn's live SSE stream so
 * the progress checklist whispers and the ComposerPet owl stay in lockstep.
 */
export function deriveTurnPetActivity({
  events,
  stageSteps,
  streaming,
  failed,
}: {
  events?: StreamEvent[];
  stageSteps?: StageStepTiming[];
  streaming: boolean;
  failed: boolean;
}): ComposerPetActivityPhase {
  if (!streaming) {
    return failed ? "interrupted" : "idle";
  }

  // Prefer the latest open tool call (most specific real signal).
  if (events?.length) {
    const closedCallIds = new Set<string>();
    for (let i = events.length - 1; i >= 0; i -= 1) {
      const ev = events[i];
      const meta = (ev.metadata ?? {}) as Record<string, unknown>;
      const callId = String(meta.call_id ?? "").trim();
      if (ev.type === "tool_result") {
        if (callId) closedCallIds.add(callId);
        continue;
      }
      if (ev.type === "tool_call") {
        if (callId && closedCallIds.has(callId)) continue;
        const toolName = String(meta.tool ?? meta.name ?? ev.content ?? "").trim();
        if (toolName) return classifyToolName(toolName);
      }
    }
  }

  // Fall back to the latest open stage.
  if (stageSteps?.length) {
    for (let i = stageSteps.length - 1; i >= 0; i -= 1) {
      const st = stageSteps[i];
      if (st.endedAt === null && st.name) {
        return classifyStageName(st.name);
      }
    }
  }

  return "thinking";
}

function extractPageHintFromArgs(args: Record<string, unknown>): string | null {
  const single = args.page ?? args.page_number ?? args.locator;
  if (typeof single === "number" && Number.isFinite(single) && single > 0) {
    return String(Math.floor(single));
  }
  const start = args.start_page ?? args.page_start;
  const end = args.end_page ?? args.page_end;
  if (
    typeof start === "number" &&
    Number.isFinite(start) &&
    start > 0 &&
    typeof end === "number" &&
    Number.isFinite(end) &&
    end >= start
  ) {
    return start === end ? String(Math.floor(start)) : `${Math.floor(start)}–${Math.floor(end)}`;
  }
  const pages = args.pages;
  if (Array.isArray(pages) && pages.length > 0) {
    const nums = pages
      .map((p) => Number(p))
      .filter((n) => Number.isFinite(n) && n > 0)
      .map((n) => Math.floor(n))
      .sort((a, b) => a - b);
    if (nums.length === 1) return String(nums[0]);
    if (nums.length > 1) {
      return nums[0] === nums[nums.length - 1]
        ? String(nums[0])
        : `${nums[0]}–${nums[nums.length - 1]}`;
    }
  }
  return null;
}

const TOOL_LABELS_ZH = {
  visualWithTitle: (title: string) => `绘制交互图解 · ${title}`,
  visualGeneric: "绘制交互图解",
  readPage: (page: string) => `翻阅教材第 ${page} 页`,
  readGeneric: "翻阅当前教材原文",
  searchMaterials: "在已挂载资料中定位原文",
  verifySolver: "用验算引擎核对结果",
  webSearch: "查阅外部参考资料",
  quiz: "准备随堂小测验",
};

const TOOL_LABELS_EN = {
  visualWithTitle: (title: string) => `Drawing visual · ${title}`,
  visualGeneric: "Drawing interactive visual",
  readPage: (page: string) => `Reading textbook p.${page}`,
  readGeneric: "Reading textbook passages",
  searchMaterials: "Searching mounted study materials",
  verifySolver: "Verifying result with solver",
  webSearch: "Checking external references",
  quiz: "Preparing quick check",
};

function humanizeToolCallTitle(
  toolName: string,
  meta: Record<string, unknown>,
  zh: boolean,
): string | null {
  const lower = toolName.toLowerCase();
  const rawArgs = (meta.arguments ?? meta.args ?? meta.input ?? {}) as Record<
    string,
    unknown
  >;
  const args = rawArgs && typeof rawArgs === "object" ? rawArgs : {};
  const pageHint = extractPageHintFromArgs(args);
  const labels = zh ? TOOL_LABELS_ZH : TOOL_LABELS_EN;

  if (lower.includes("show_inline_visual") || lower.includes("visualize") || lower.includes("diagram")) {
    const title = typeof args.title === "string" ? args.title.trim() : "";
    if (title) {
      const clipped = title.length > 18 ? `${title.slice(0, 18)}…` : title;
      return labels.visualWithTitle(clipped);
    }
    return labels.visualGeneric;
  }

  if (
    lower.includes("read_material") ||
    lower.includes("reading_lookup") ||
    lower.includes("material_page") ||
    lower.includes("page_text")
  ) {
    if (pageHint) {
      return labels.readPage(pageHint);
    }
    return labels.readGeneric;
  }

  if (lower.includes("search_material") || lower.includes("rag") || lower.includes("retriev") || lower.includes("kb")) {
    return labels.searchMaterials;
  }

  if (lower.includes("sympy") || lower.includes("python") || lower.includes("verify") || lower.includes("calc")) {
    return labels.verifySolver;
  }

  if (lower.includes("web_search") || lower.includes("search_web") || lower.includes("fetch_url")) {
    return labels.webSearch;
  }

  if (lower.includes("quiz") || lower.includes("quick_check")) {
    return labels.quiz;
  }

  return null;
}

function projectObservedToolSteps({
  events,
  streaming,
  failed,
  zh,
  nowMs,
}: {
  events: StreamEvent[];
  streaming: boolean;
  failed: boolean;
  zh: boolean;
  nowMs: number;
}): TaskStepItem[] {
  const resultTimes = new Map<string, number>();
  for (const ev of events) {
    if (ev.type !== "tool_result") continue;
    const meta = (ev.metadata ?? {}) as Record<string, unknown>;
    const callId = String(meta.call_id ?? "").trim();
    const stamp = Number(ev.timestamp) * 1000;
    if (callId && Number.isFinite(stamp)) {
      resultTimes.set(callId, stamp);
    }
  }

  const projected: TaskStepItem[] = [];
  for (let i = 0; i < events.length; i += 1) {
    const ev = events[i];
    if (ev.type !== "tool_call") continue;
    const meta = (ev.metadata ?? {}) as Record<string, unknown>;
    const toolName = String(meta.tool ?? meta.name ?? ev.content ?? "").trim();
    if (!toolName) continue;
    const title = humanizeToolCallTitle(toolName, meta, zh);
    if (!title) continue;

    const callId = String(meta.call_id ?? "").trim();
    const startMs = Number(ev.timestamp) * 1000;
    const endMs = callId ? resultTimes.get(callId) : undefined;
    const hasLaterEvent = i < events.length - 1 && !streaming;
    const done = endMs !== undefined || hasLaterEvent;

    let duration = "";
    if (done && endMs !== undefined && Number.isFinite(startMs)) {
      duration = formatStepDuration(Math.max(0, endMs - startMs));
    } else if (!done && streaming && Number.isFinite(startMs)) {
      duration = formatGentleDuration(Math.max(0, nowMs - startMs), {
        hideUnderMs: 3000,
        wholeSeconds: true,
      });
    }

    const status: TaskStepStatus = done
      ? "done"
      : streaming
        ? "in_progress"
        : failed
          ? "failed"
          : "done";

    // Merge consecutive identical tool step titles cleanly.
    const prev = projected[projected.length - 1];
    if (prev && prev.title === title) {
      prev.status = status;
      if (duration) prev.detail = duration;
      continue;
    }

    projected.push({
      id: `tool-${callId || i}`,
      title,
      status,
      detail: duration || undefined,
      retryable: status === "failed",
    });
    if (projected.length >= 4) break;
  }

  return projected;
}

function parseSnapshotEvent(event: StreamEvent): TaskStepItem[] | null {
  if (event.type !== "progress") return null;
  const meta = event.metadata;
  if (!meta || typeof meta !== "object") return null;
  const rawSnap = (meta as Record<string, unknown>).steps_snapshot;
  if (!rawSnap || typeof rawSnap !== "object") return null;
  const rawList = (rawSnap as Record<string, unknown>).steps;
  if (!Array.isArray(rawList) || rawList.length === 0) return null;

  const parsed: TaskStepItem[] = [];
  for (let i = 0; i < rawList.length && parsed.length < 12; i += 1) {
    const item = rawList[i];
    if (!item || typeof item !== "object") continue;
    const rec = item as Record<string, unknown>;
    const title = String(rec.title ?? "").trim();
    if (!title) continue;
    const rawStatus = String(rec.status ?? "pending").trim() as TaskStepStatus;
    const status: TaskStepStatus = VALID_STATUSES.has(rawStatus)
      ? rawStatus
      : "pending";
    parsed.push({
      id: String(rec.id ?? `step-${i + 1}`).trim() || `step-${i + 1}`,
      title,
      status,
      detail: rec.detail ? String(rec.detail).trim() : undefined,
      retryable: Boolean(rec.retryable),
      approvalToken: rec.approval_token ? String(rec.approval_token) : undefined,
      traceGroupId: rec.trace_group_id ? String(rec.trace_group_id) : undefined,
    });
  }
  return parsed.length ? parsed : null;
}

function reconcileSettledSteps(
  steps: TaskStepItem[],
  { streaming, failed }: { streaming: boolean; failed: boolean },
): TaskStepItem[] {
  if (streaming) return steps;
  return steps.map((step) => {
    if (step.status === "in_progress") {
      return {
        ...step,
        status: failed ? "failed" : "done",
        retryable: failed ? true : step.retryable,
      };
    }
    if (step.status === "waiting_approval" && failed) {
      return { ...step, status: "skipped", approvalToken: undefined };
    }
    return step;
  });
}

function matchPipelineTail(observedNames: string[]): readonly string[] | null {
  if (!observedNames.length) return null;
  for (const pipeline of KNOWN_PIPELINE_SEQUENCES) {
    // Only extrapolate upcoming pending steps if every observed stage so far
    // belongs to this pipeline (e.g. Deep Research / Visualize / KB-grounded chat).
    const allKnown = observedNames.every((name) => pipeline.includes(name));
    if (!allKnown) continue;
    const lastIndex = pipeline.indexOf(observedNames[observedNames.length - 1]);
    if (lastIndex >= 0) {
      return pipeline;
    }
  }
  return null;
}

function hasFlowingAnswerText(events?: StreamEvent[]): boolean {
  if (!events?.length) return false;
  for (let i = events.length - 1; i >= 0; i -= 1) {
    const ev = events[i];
    if (ev.type === "content" && typeof ev.content === "string" && ev.content.trim().length > 0) {
      return true;
    }
  }
  return false;
}

/**
 * Derive a unified checklist from either explicit replayable `steps_snapshot`
 * progress events, observed concrete tool calls, or deterministic stage timings.
 */
export function buildChecklistFromTurn({
  events,
  stageSteps,
  streaming,
  failed,
  zh,
  nowMs,
  hasStreamingContent,
}: {
  events?: StreamEvent[];
  stageSteps: StageStepTiming[];
  streaming: boolean;
  failed: boolean;
  zh: boolean;
  nowMs: number;
  hasStreamingContent?: boolean;
}): TaskStepItem[] {
  // 1. Prefer the latest explicit declarative `steps_snapshot` event.
  if (events?.length) {
    for (let i = events.length - 1; i >= 0; i -= 1) {
      const parsed = parseSnapshotEvent(events[i]);
      if (parsed) {
        return reconcileSettledSteps(parsed, { streaming, failed });
      }
    }
  }

  if (!stageSteps.length) return [];

  const textFlowing = Boolean(hasStreamingContent) || hasFlowingAnswerText(events);

  // 2. When a chat/reading turn has only 1 generic stage (e.g. `responding` or `exploring`)
  //    but real `tool_call` events arrived in the SSE stream, surface those concrete
  //    reading/visual/solver actions ahead of the final writing step so learners see
  //    real transparent work instead of a blank "1/1" ticket.
  const isSingleGenericStage =
    stageSteps.length === 1 &&
    (stageSteps[0].name === "responding" || stageSteps[0].name === "exploring" || stageSteps[0].name === "");

  if (isSingleGenericStage && events?.length) {
    const toolSteps = projectObservedToolSteps({
      events,
      streaming,
      failed,
      zh,
      nowMs,
    });
    if (toolSteps.length > 0) {
      const hasOpenTool = toolSteps.some((s) => s.status === "in_progress");
      const hasFailedTool = toolSteps.some((s) => s.status === "failed");
      const finalStage = stageSteps[0];
      const finalDone = finalStage.endedAt !== null;
      const finalStatus: TaskStepStatus = finalDone
        ? "done"
        : streaming
          ? hasOpenTool
            ? "pending"
            : "in_progress"
          : failed && !hasFailedTool
            ? "failed"
            : "done";

      const finalTitle = textFlowing
        ? labelForStage("writing", zh)
        : labelForStage("responding", zh);

      const finalDuration =
        finalDone && finalStage.endedAt !== null
          ? formatStepDuration(Math.max(0, finalStage.endedAt - finalStage.startedAt))
          : finalStatus === "in_progress"
            ? formatGentleDuration(Math.max(0, nowMs - finalStage.startedAt), {
                hideUnderMs: 3000,
                wholeSeconds: true,
              })
            : "";

      return reconcileSettledSteps(
        [
          ...toolSteps,
          {
            id: `${finalStage.name || "responding"}-final`,
            title: finalTitle,
            status: finalStatus,
            detail: finalDuration || undefined,
            retryable: finalStatus === "failed",
          },
        ],
        { streaming, failed },
      );
    }
  }

  // 3. Map observed stages onto checklist items, appending genuine pending steps
  //    only when the run matches a known deterministic multi-stage pipeline.
  const items: TaskStepItem[] = stageSteps.map((step, index) => {
    const done = step.endedAt !== null;
    const duration = done
      ? formatStepDuration(step.endedAt! - step.startedAt)
      : streaming
        ? formatStepDuration(Math.max(0, nowMs - step.startedAt))
        : "";
    const status: TaskStepStatus = done
      ? "done"
      : streaming
        ? "in_progress"
        : "failed";
    const resolvedName =
      step.name === "responding" && status === "in_progress" && textFlowing
        ? "writing"
        : step.name;
    return {
      id: `${step.name || "stage"}-${index}`,
      title: labelForStage(resolvedName, zh) || step.name,
      status,
      detail: duration || undefined,
      retryable: status === "failed",
    };
  });

  if (streaming) {
    const observedNames = stageSteps.map((s) => s.name).filter(Boolean);
    const pipeline = matchPipelineTail(observedNames);
    if (pipeline) {
      const lastObserved = observedNames[observedNames.length - 1];
      const lastIdx = pipeline.indexOf(lastObserved);
      for (let i = lastIdx + 1; i < pipeline.length; i += 1) {
        const upcoming = pipeline[i];
        if (!observedNames.includes(upcoming)) {
          items.push({
            id: `upcoming-${upcoming}`,
            title: labelForStage(upcoming, zh),
            status: "pending",
          });
        }
      }
    }
  }

  return reconcileSettledSteps(items, { streaming, failed });
}
