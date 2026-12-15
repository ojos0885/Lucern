import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

import AttachmentProcessingStatus from "@/components/chat/home/AttachmentProcessingStatus";
import ComposerPet from "@/components/chat/home/ComposerPet";
import KbTaskLogs from "@/components/knowledge/KbTaskLogs";
import { InlineVisualCard } from "@/components/visualize/InlineVisualCard";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { TurnStageBar } from "@/features/chat/stages/TurnStageBar";
import {
  buildChecklistFromTurn,
  deriveTurnPetActivity,
  formatGentleDuration,
  resolveLongWaitHint,
} from "@/features/chat/stages/step-checklist-selector";
import { buildPyodideChecklist } from "@/features/lab/model/pyodide-checklist";
import {
  PET_GRID_H,
  PET_GRID_W,
  buildPetFrame,
  resolvePetMood,
  type ComposerPetMood,
} from "@/lib/composer-pet";
import type { KnowledgeBase } from "@/lib/knowledge-helpers";

let mockLang = "zh";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && typeof opts.count !== "undefined") {
        return key.replace("{{count}}", String(opts.count));
      }
      if (opts && typeof opts.seconds !== "undefined") {
        return key.replace("{{seconds}}", String(opts.seconds));
      }
      return key;
    },
    i18n: { language: mockLang },
  }),
}));

vi.mock("@/components/common/ProcessLogs", () => ({
  default: () => <div data-testid="mock-process-logs">Raw Process Logs</div>,
}));

vi.mock("@/components/visualize/VisualizationViewer", () => ({
  default: () => <div data-testid="mock-visual-viewer" />,
}));

afterEach(() => {
  cleanup();
  mockLang = "zh";
  vi.useRealTimers();
});

function makeStreamEvent(
  type: StreamEvent["type"],
  timestamp: number,
  metadata: Record<string, unknown>,
  content = "",
): StreamEvent {
  return {
    type,
    timestamp,
    content,
    metadata,
    source: "chat",
    stage: "responding",
  };
}

describe("v1.2.8 humane live progress checklist", () => {
  it("renders a streamlined single-step bar without 1/1 nesting and hides <3s timer", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-15T10:00:01.500Z"));
    const startedAt = new Date("2026-12-15T10:00:00.000Z").getTime();

    render(
      <TurnStageBar
        steps={[{ name: "responding", startedAt, endedAt: null }]}
        streaming
        failed={false}
      />,
    );

    const card = screen.getByTestId("turn-step-checklist");
    expect(card).toHaveAttribute("data-single-step", "true");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByText(/1\/1/)).toBeNull();
    expect(screen.getByText("理清讲解思路")).toBeInTheDocument();
    expect(screen.queryByText(/\d+(\.\d)?s/)).toBeNull();
  });

  it("shows calm whole-second elapsed time >=3s and honest phase-aware whispers >=10s and >=25s", () => {
    expect(formatGentleDuration(1800)).toBe("");
    expect(formatGentleDuration(3400)).toBe("3s");
    expect(formatGentleDuration(12400)).toBe("12s");

    expect(
      resolveLongWaitHint({ phase: "thinking", elapsedMs: 9000, zh: true }),
    ).toBeNull();
    expect(
      resolveLongWaitHint({ phase: "drawing", elapsedMs: 12000, zh: true }),
    ).toContain("交互画布");
    expect(
      resolveLongWaitHint({
        phase: "reading",
        elapsedMs: 26000,
        zh: true,
        inReadingWorkspace: true,
      }),
    ).toContain("翻阅左侧教材");

    vi.useFakeTimers();
    const startedAt = new Date("2026-12-15T10:00:00.000Z").getTime();
    vi.setSystemTime(startedAt + 12_000);

    render(
      <TurnStageBar
        steps={[{ name: "responding", startedAt, endedAt: null }]}
        streaming
        failed={false}
      />,
    );

    expect(screen.getByText("12s")).toBeInTheDocument();
    expect(screen.getByText(/问题较深，正在仔细推演每一步/)).toBeInTheDocument();
  });

  it("projects real tool_call events ahead of final writing on a single generic stage", () => {
    const t0 = 1_700_000_000;
    const events: StreamEvent[] = [
      makeStreamEvent("tool_call", t0, {
        call_id: "c1",
        tool: "read_material_page",
        arguments: { page: 61 },
      }),
      makeStreamEvent("tool_result", t0 + 1.2, { call_id: "c1" }),
      makeStreamEvent("tool_call", t0 + 1.3, {
        call_id: "c2",
        tool: "show_inline_visual",
        arguments: { title: "正态分布密度曲线" },
      }),
      makeStreamEvent("tool_result", t0 + 3.8, { call_id: "c2" }),
    ];

    const steps = buildChecklistFromTurn({
      events,
      stageSteps: [{ name: "responding", startedAt: t0 * 1000, endedAt: null }],
      streaming: true,
      failed: false,
      zh: true,
      nowMs: (t0 + 5) * 1000,
      hasStreamingContent: true,
    });

    expect(steps.map((s) => s.title)).toEqual([
      "翻阅教材第 61 页",
      "绘制交互图解 · 正态分布密度曲线",
      "正在书写讲解",
    ]);
    expect(steps[0].status).toBe("done");
    expect(steps[1].status).toBe("done");
    expect(steps[2].status).toBe("in_progress");
  });

  it("retires settled TurnStageBar when learner starts typing next draft, while keeping interrupted runs for retry", () => {
    const settledSteps = [{ name: "responding", startedAt: 1000, endedAt: 4200 }];
    const { container, rerender } = render(
      <TurnStageBar
        steps={settledSteps}
        streaming={false}
        failed={false}
        composerHasDraft={false}
      />,
    );
    expect(screen.getByTestId("turn-step-checklist")).toBeInTheDocument();

    rerender(
      <TurnStageBar
        steps={settledSteps}
        streaming={false}
        failed={false}
        composerHasDraft
      />,
    );
    expect(container.firstChild).toBeNull();

    const onRetry = vi.fn();
    rerender(
      <TurnStageBar
        steps={[{ name: "responding", startedAt: 1000, endedAt: null }]}
        streaming={false}
        failed
        composerHasDraft
        onRetryStep={onRetry}
      />,
    );
    expect(screen.getByTestId("turn-step-checklist")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("v1.2.8 ComposerPet semantic moods and late-night lantern", () => {
  it("derives reading, drawing, verifying, and interrupted activity phases accurately", () => {
    expect(
      deriveTurnPetActivity({
        events: [
          makeStreamEvent("tool_call", 1, {
            call_id: "r1",
            tool: "read_material_page",
          }),
        ],
        stageSteps: [{ name: "responding", startedAt: 1000, endedAt: null }],
        streaming: true,
        failed: false,
      }),
    ).toBe("reading");

    expect(
      deriveTurnPetActivity({
        events: [
          makeStreamEvent("tool_call", 1, {
            call_id: "v1",
            tool: "show_inline_visual",
          }),
        ],
        stageSteps: [{ name: "responding", startedAt: 1000, endedAt: null }],
        streaming: true,
        failed: false,
      }),
    ).toBe("drawing");

    expect(
      deriveTurnPetActivity({
        events: [
          makeStreamEvent("tool_call", 1, {
            call_id: "s1",
            tool: "sympy_verify",
          }),
        ],
        stageSteps: [{ name: "responding", startedAt: 1000, endedAt: null }],
        streaming: true,
        failed: false,
      }),
    ).toBe("verifying");

    expect(
      deriveTurnPetActivity({
        events: [],
        stageSteps: [{ name: "responding", startedAt: 1000, endedAt: null }],
        streaming: false,
        failed: true,
      }),
    ).toBe("interrupted");
  });

  it("keeps all 12 moods inside the 25x22 grid and lights idle lantern only at late night", () => {
    const allMoods: ComposerPetMood[] = [
      "idle",
      "curious",
      "thinking",
      "reading",
      "drawing",
      "verifying",
      "interrupted",
      "done",
      "sleep",
      "love",
      "carried",
      "land",
    ];
    for (const mood of allMoods) {
      for (let t = 0; t < 24; t += 1) {
        const frame = buildPetFrame(mood, t, 0);
        expect(frame.runs.length).toBeGreaterThan(20);
        for (const run of frame.runs) {
          expect(run.x).toBeGreaterThanOrEqual(0);
          expect(run.y).toBeGreaterThanOrEqual(0);
          expect(run.x + run.w).toBeLessThanOrEqual(PET_GRID_W);
          expect(run.y).toBeLessThan(PET_GRID_H);
        }
      }
    }

    expect(buildPetFrame("idle", 3).glow).toBe(0);
    expect(buildPetFrame("idle", 3, 0, { lateNight: true }).glow).toBeGreaterThan(0);
    expect(buildPetFrame("reading", 3).glow).toBeGreaterThan(0);
    expect(buildPetFrame("drawing", 3).glow).toBeGreaterThan(0);
    expect(buildPetFrame("interrupted", 3).glow).toBeGreaterThan(0);

    const base = {
      petted: false,
      busy: false,
      justFinished: false,
      typing: false,
      hovered: false,
      sleepy: false,
    };
    expect(resolvePetMood({ ...base, busy: true, activityPhase: "reading" })).toBe("reading");
    expect(resolvePetMood({ ...base, busy: true, activityPhase: "drawing" })).toBe("drawing");
    expect(resolvePetMood({ ...base, busy: true, activityPhase: "verifying" })).toBe("verifying");
    expect(resolvePetMood({ ...base, activityPhase: "interrupted" })).toBe("interrupted");
  });

  it("reflects semantic activityPhase in ComposerPet data-state", () => {
    const { rerender } = render(
      <ComposerPet busy typing={false} activityPhase="reading" />,
    );
    expect(screen.getByRole("button")).toHaveAttribute("data-state", "reading");

    rerender(<ComposerPet busy typing={false} activityPhase="drawing" />);
    expect(screen.getByRole("button")).toHaveAttribute("data-state", "drawing");

    rerender(<ComposerPet busy={false} typing={false} activityPhase="interrupted" />);
    expect(screen.getByRole("button")).toHaveAttribute("data-state", "interrupted");
  });
});

describe("v1.2.8 unified sibling waiting states", () => {
  it("renders calm non-warning fallback icon in AttachmentProcessingStatus while keeping warning for failed", () => {
    const { container } = render(
      <AttachmentProcessingStatus
        items={[
          {
            attachmentId: "a1",
            filename: "textbook.pdf",
            phase: "fallback",
            detail: "Local direct text extraction active",
          },
          {
            attachmentId: "a2",
            filename: "broken.pdf",
            phase: "failed",
            detail: "Corrupted header",
          },
          {
            attachmentId: "a3",
            filename: "notes.pdf",
            phase: "parsing",
            detail: "",
          },
        ]}
      />,
    );

    expect(container.querySelector('[data-phase-icon="fallback"]')).not.toBeNull();
    expect(container.querySelector('[data-phase-icon="failed"]')).not.toBeNull();
    expect(container.querySelector('[data-phase-icon="active"].dt-step-pulse')).not.toBeNull();
    expect(screen.getByText("checklist.action.viewTechnicalDetails")).toBeInTheDocument();
    expect(screen.getByText("Failure details")).toBeInTheDocument();
  });

  it("renders keepReadingHint and unified pulse dot on InlineVisualCard streaming skeleton", () => {
    const { container } = render(
      <InlineVisualCard
        segmentKey="vis-1"
        data={{
          result: null,
          title: "导数几何意义",
          visualizer: "canvas",
          description: "",
          loadingMessages: ["正在布局切线与割线…"],
          streaming: true,
        }}
      />,
    );

    expect(screen.getByTestId("inline-visual-skeleton")).toBeInTheDocument();
    expect(container.querySelector(".dt-step-pulse")).not.toBeNull();
    expect(screen.getByText("inlineVisual.keepReadingHint")).toBeInTheDocument();
  });

  it("collapses raw ProcessLogs by default in KbTaskLogs unless an error occurred", () => {
    const kb = {
      name: "Calculus",
      status: "processing",
      statistics: { raw_documents: 1 },
      progress: {
        task_id: "t1",
        stage: "processing_documents",
        phase: "parsing",
        progress_known: false,
        progress_percent: 0,
      },
    } as KnowledgeBase;

    const { container, rerender } = render(<KbTaskLogs kb={kb} />);
    const details = container.querySelector("details[data-kb-raw-logs]");
    expect(details).not.toBeNull();
    expect(details).not.toHaveAttribute("open");
    expect(screen.getByRole("progressbar")).toBeInTheDocument();

    rerender(
      <KbTaskLogs
        kb={kb}
        task={{
          taskId: "t1",
          kind: "upload",
          label: "Calculus",
          executing: false,
          logs: ["err"],
          error: "Parser crashed",
        }}
      />,
    );
    expect(container.querySelector("details[data-kb-raw-logs]")).toHaveAttribute("open");
  });

  it("uses learner-friendly Pyodide checklist labels without raw WASM/Worker jargon", () => {
    const zhRes = buildPyodideChecklist({
      event: { stage: "init_wasm", sourceKind: "local", detail: "boot" },
      packages: ["numpy", "sympy"],
      zh: true,
    });
    const zhTitles = zhRes.steps.map((s) => s.title).join(" | ");
    expect(zhTitles).not.toMatch(/WASM|\/pyodide\/|Worker/i);
    expect(zhTitles).toContain("准备本机演算环境");
    expect(zhTitles).toContain("加载本机数学引擎");
    expect(zhTitles).toContain("正在本机安全验算");
    expect(zhRes.steps.every((s) => !s.technicalDetail)).toBe(true);

    const errRes = buildPyodideChecklist({
      event: { stage: "error", sourceKind: "local", detail: "OOM" },
      packages: [],
      errorMessage: "内存不足",
      zh: true,
    });
    const runtimeStep = errRes.steps.find((s) => s.id === "runtime");
    expect(runtimeStep?.technicalDetail).toContain("local /pyodide/ WASM");
  });
});
