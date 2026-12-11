import type { StreamEvent } from "@/features/chat/model/protocol";
import type {
  TaskStepItem,
  TaskStepStatus,
} from "@/components/activity/StepChecklist";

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
  exploring: "检索与分析上下文",
  context_exploration: "检索上下文",
  summarize_context: "整理上下文摘要",
  responding: "生成最终回答",
  retrieval: "检索知识库资料",
  retrieving: "整理学习资料与引文",
  script_writing: "编写双人讲解脚本",
  voice_generation: "逐句合成音频",
  publishing: "对齐字幕时间戳并发布",
  rephrasing: "优化检索问题",
  decomposing: "拆解研究子主题",
  researching: "多源深度检索与核验",
  reporting: "综合撰写报告",
  analyzing: "分析题目与考点",
  generating: "生成内容",
  reviewing: "校验质量与依据",
  ideation: "构思题目与考点",
  generation: "编写题目与解析",
  concept_analysis: "分析核心概念",
  concept_design: "设计可视化结构",
  code_generation: "编写渲染代码",
  code_retry: "修正渲染代码",
  render_output: "渲染最终画面",
  summary: "生成小结",
  solving: "分步推演求解",
  planning: "制定执行步骤",
  reflecting: "复核推理严谨性",
};

const STAGE_LABELS_EN: Record<string, string> = {
  retrieving: "Gathering sources & citations",
  script_writing: "Writing grounded script",
  voice_generation: "Synthesizing audio lines",
  publishing: "Aligning timestamps & publishing",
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

/**
 * Derive a unified checklist from either explicit replayable `steps_snapshot`
 * progress events or observed deterministic stage timings.
 */
export function buildChecklistFromTurn({
  events,
  stageSteps,
  streaming,
  failed,
  zh,
  nowMs,
}: {
  events?: StreamEvent[];
  stageSteps: StageStepTiming[];
  streaming: boolean;
  failed: boolean;
  zh: boolean;
  nowMs: number;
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

  // 2. Map observed stages onto checklist items, appending genuine pending steps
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
    return {
      id: `${step.name || "stage"}-${index}`,
      title: labelForStage(step.name, zh) || step.name,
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
