import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StepChecklist, type TaskStepItem } from "@/components/activity/StepChecklist";
import { TurnStageBar } from "@/features/chat/stages/TurnStageBar";
import {
  buildChecklistFromTurn,
  buildStageSteps,
} from "@/features/chat/stages/step-checklist-selector";
import type { StreamEvent } from "@/features/chat/model/protocol";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && typeof opts.count === "number"
        ? key.replace("{{count}}", String(opts.count))
        : key,
    i18n: { language: "en" },
  }),
}));

afterEach(cleanup);

describe("R85 StepChecklist & declarative step selector", () => {
  it("renders done, in_progress, pending, waiting_approval, and failed states with callbacks", () => {
    const onRetry = vi.fn();
    const onApprove = vi.fn();
    const onSkip = vi.fn();
    const steps: TaskStepItem[] = [
      { id: "1", title: "Parse PDF outline", status: "done", detail: "0.4s" },
      { id: "2", title: "Inspect scanned formulas", status: "in_progress", detail: "8/14" },
      { id: "3", title: "Confirm batch VLM OCR", status: "waiting_approval", approvalToken: "a1" },
      { id: "4", title: "Upload vector index", status: "failed", retryable: true },
      { id: "5", title: "Open immersive reader", status: "pending" },
    ];

    render(
      <StepChecklist
        steps={steps}
        onRetryStep={onRetry}
        onApproveStep={onApprove}
        onSkipStep={onSkip}
        renderStepDetail={(s) => (s.id === "1" ? <span>Parsed 18 chapters</span> : null)}
      />,
    );

    expect(screen.getByText("Parse PDF outline")).toBeInTheDocument();
    expect(screen.getByText("Inspect scanned formulas")).toBeInTheDocument();
    expect(screen.getByText("Open immersive reader")).toBeInTheDocument();

    // Progressive disclosure: click step 1 to inspect trace detail
    fireEvent.click(screen.getByText("Parse PDF outline"));
    expect(screen.getByText("Parsed 18 chapters")).toBeInTheDocument();

    // Inline approval & retry callbacks
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(onApprove).toHaveBeenCalledWith(expect.objectContaining({ id: "3" }));

    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(onSkip).toHaveBeenCalledWith(expect.objectContaining({ id: "3" }));

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledWith(expect.objectContaining({ id: "4" }));
  });

  it("folds settled runs into a 1-line summary bar and expands on click", () => {
    const steps: TaskStepItem[] = [
      { id: "1", title: "Step A", status: "done" },
      { id: "2", title: "Step B", status: "done" },
    ];
    render(
      <StepChecklist
        steps={steps}
        collapsible
        defaultCollapsed
        summaryLabel="Completed · 2 steps"
        summaryDetail="2.4s"
      />,
    );

    expect(screen.getByText("Completed · 2 steps")).toBeInTheDocument();
    expect(screen.queryByText("Step A")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Completed · 2 steps/i }));
    expect(screen.getByText("Step A")).toBeInTheDocument();
    expect(screen.getByText("Step B")).toBeInTheDocument();
  });

  it("prefers explicit replayable steps_snapshot events and reconciles settled runs", () => {
    const events: StreamEvent[] = [
      {
        type: "progress",
        content: "",
        source: "plan_steps",
        stage: "",
        timestamp: 1000,
        metadata: {
          trace_kind: "steps_snapshot",
          steps_snapshot: {
            version: 1,
            steps: [
              { id: "p1", title: "Scan chapter headings", status: "done", detail: "0.5s" },
              { id: "p2", title: "Verify theorem proof", status: "in_progress" },
              { id: "p3", title: "Generate review flashcards", status: "pending" },
            ],
          },
        },
      } as StreamEvent,
    ];

    const live = buildChecklistFromTurn({
      events,
      stageSteps: [],
      streaming: true,
      failed: false,
      zh: false,
      nowMs: 1_002_000,
    });
    expect(live.map((s) => s.status)).toEqual(["done", "in_progress", "pending"]);

    // Once turn settles without failure, lingering in_progress closes cleanly to done.
    const settled = buildChecklistFromTurn({
      events,
      stageSteps: [],
      streaming: false,
      failed: false,
      zh: false,
      nowMs: 1_005_000,
    });
    expect(settled.map((s) => s.status)).toEqual(["done", "done", "pending"]);

    // On failure, lingering in_progress freezes as failed & retryable while preserving done.
    const errored = buildChecklistFromTurn({
      events,
      stageSteps: [],
      streaming: false,
      failed: true,
      zh: false,
      nowMs: 1_005_000,
    });
    expect(errored.map((s) => s.status)).toEqual(["done", "failed", "pending"]);
    expect(errored[1].retryable).toBe(true);
  });

  it("extrapolates upcoming pending steps for known deterministic multi-stage pipelines", () => {
    const events: StreamEvent[] = [
      { type: "stage_start", stage: "decomposing", timestamp: 10, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_end", stage: "decomposing", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_start", stage: "researching", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
    ];
    const stageSteps = buildStageSteps(events);
    const items = buildChecklistFromTurn({
      events,
      stageSteps,
      streaming: true,
      failed: false,
      zh: true,
      nowMs: 13_500,
    });

    expect(items).toHaveLength(3);
    expect(items[0]).toMatchObject({ title: "拆解研究子主题", status: "done", detail: "1.5s" });
    expect(items[1]).toMatchObject({ title: "多源深度检索与核验", status: "in_progress" });
    expect(items[2]).toMatchObject({ title: "综合撰写报告", status: "pending" });
  });
});

describe("TurnStageBar quiet editorial timeline redesign", () => {
  it("shows concise overview header when expanded during streaming without duplicating active title, icon, or timer", () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(23_500);
      const events: StreamEvent[] = [
        { type: "stage_start", stage: "decomposing", timestamp: 10, content: "", source: "", metadata: {} } as StreamEvent,
        { type: "stage_end", stage: "decomposing", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
        { type: "stage_start", stage: "researching", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
      ];
      const stageSteps = buildStageSteps(events);

      const { container } = render(
        <TurnStageBar steps={stageSteps} events={events} streaming failed={false} />,
      );

      expect(container.querySelector('[data-turn-stages="true"]')).not.toBeNull();
      const root = screen.getByTestId("turn-step-checklist");
      expect(root).toHaveAttribute("data-expanded", "true");

      // Header shows concise status overview ONLY ("Processing · 2/3")
      const toggleBtn = screen.getByRole("button", { expanded: true });
      expect(toggleBtn.textContent).toContain("Processing · 2/3");
      expect(toggleBtn.textContent).not.toContain("researching");
      expect(toggleBtn.textContent).not.toContain("12s");
      expect(toggleBtn.textContent).not.toContain("14s");

      // Active step title, breathing pulse dot, and live timer appear ONCE (in row 2, not duplicated in header)
      expect(screen.getAllByText("researching")).toHaveLength(1);
      expect(screen.getAllByText("12s")).toHaveLength(1);
      expect(root.querySelectorAll(".dt-step-pulse")).toHaveLength(1);

      // aria-live is off <ol> and lives on dedicated sr-only status span without numeric timers
      const list = screen.getByRole("list");
      expect(list).not.toHaveAttribute("aria-live");
      const liveRegion = root.querySelector('span[role="status"][aria-live="polite"]');
      expect(liveRegion).not.toBeNull();
      expect(liveRegion?.textContent).toContain("researching");
      expect(liveRegion?.textContent).not.toContain("12s");
      expect(liveRegion?.textContent).not.toContain("1.5s");

      // Collapsing during streaming unmounts <ol> and moves active title + single timer into the 1-line bar
      fireEvent.click(toggleBtn);
      expect(screen.queryByRole("list")).toBeNull();
      expect(screen.getByText("researching")).toBeInTheDocument();
      expect(screen.getByText("14s")).toBeInTheDocument();
      expect(root.querySelectorAll(".dt-step-pulse")).toHaveLength(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("folds settled turns cleanly and keeps interrupted turns expanded with retry callback", () => {
    const settledEvents: StreamEvent[] = [
      { type: "stage_start", stage: "decomposing", timestamp: 10, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_end", stage: "decomposing", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_start", stage: "researching", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_end", stage: "researching", timestamp: 13.5, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_start", stage: "reporting", timestamp: 13.5, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_end", stage: "reporting", timestamp: 15.0, content: "", source: "", metadata: {} } as StreamEvent,
    ];
    const settledSteps = buildStageSteps(settledEvents);

    const { rerender } = render(
      <TurnStageBar steps={settledSteps} events={settledEvents} streaming={false} failed={false} />,
    );

    expect(screen.getByText("Completed · 3 steps")).toBeInTheDocument();
    expect(screen.getByText("5.0s")).toBeInTheDocument();
    expect(screen.queryByRole("list")).toBeNull();

    // Expand settled summary on demand
    fireEvent.click(screen.getByRole("button", { name: /Completed · 3 steps/i }));
    expect(screen.getByRole("list")).toBeInTheDocument();
    expect(screen.getByText("decomposing")).toBeInTheDocument();
    expect(screen.getByText("reporting")).toBeInTheDocument();

    // Interrupted state: expanded by default with non-duplicating "Interrupted" header and working Retry CTA
    const failedEvents: StreamEvent[] = [
      { type: "stage_start", stage: "decomposing", timestamp: 10, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_end", stage: "decomposing", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
      { type: "stage_start", stage: "researching", timestamp: 11.5, content: "", source: "", metadata: {} } as StreamEvent,
    ];
    const failedSteps = buildStageSteps(failedEvents);
    const onRetry = vi.fn();

    rerender(
      <TurnStageBar
        steps={failedSteps}
        events={failedEvents}
        streaming={false}
        failed
        onRetryStep={onRetry}
      />,
    );

    const toggleBtn = screen.getByRole("button", { expanded: true });
    expect(toggleBtn.textContent).toContain("Interrupted");
    expect(toggleBtn.textContent).not.toContain("researching");
    expect(screen.getAllByText("researching")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledWith(expect.objectContaining({ status: "failed" }));
  });
});
