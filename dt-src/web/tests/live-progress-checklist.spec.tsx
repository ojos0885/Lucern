import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import {
  LiveProgressChecklist,
  normalizeChecklistSnapshot,
  type ProgressStepItem,
} from "@/shared/ui";
import { describeTraceTool, hasHumanToolLabel } from "@/lib/trace-tool-catalog";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "en" },
  }),
}));

describe("LiveProgressChecklist Phase 0 primitives", () => {
  it("renders all 7 statuses with distinct geometric glyphs and recovery actions", () => {
    const onAction = vi.fn();
    const steps: ProgressStepItem[] = [
      { id: "s1", title: "Parse PDF headings", status: "done", detail: "0.4s" },
      { id: "s2", title: "Extract key theorems", status: "in_progress", detail: "2/5" },
      { id: "s3", title: "OCR scanned diagrams", status: "waiting_approval", reason: "Requires confirmation" },
      {
        id: "s4",
        title: "Sync lecture timeline",
        status: "paused",
        reason: "Offline — waiting to reconnect",
        checkpointSaved: true,
        actions: [{ kind: "resume_checkpoint", label: "Resume", primary: true }],
      },
      { id: "s5", title: "Generate bonus summary", status: "skipped" },
      {
        id: "s6",
        title: "Upload embeddings",
        status: "failed",
        reason: "Provider rate-limited",
        technicalDetail: "HTTP 429 Retry-After: 30",
        actions: [{ kind: "retry_step", label: "Retry", primary: true }],
      },
      { id: "s7", title: "Open study workspace", status: "pending" },
    ];

    render(
      <LiveProgressChecklist
        mode="execution"
        variant="card-compact"
        steps={steps}
        summaryDetail="4.2s"
        onAction={onAction}
        dataTestId="phase0-checklist"
      />,
    );

    const root = screen.getByTestId("phase0-checklist");
    expect(root).toHaveAttribute("data-open", "true");

    // Distinct status rows & aria-current="step" only on in_progress
    for (const s of steps) {
      const row = root.querySelector(`[data-step-id="${s.id}"]`);
      expect(row).toHaveAttribute("data-step-status", s.status);
      if (s.status === "in_progress") {
        expect(row).toHaveAttribute("aria-current", "step");
      } else {
        expect(row).not.toHaveAttribute("aria-current");
      }
    }

    // Checkpoint badge + technical details progressive disclosure
    expect(screen.getByText("Progress saved")).toBeInTheDocument();
    expect(screen.queryByText("HTTP 429 Retry-After: 30")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Technical details" }));
    expect(screen.getByText("HTTP 429 Retry-After: 30")).toBeInTheDocument();

    // Action callbacks
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    expect(onAction).toHaveBeenCalledWith("resume_checkpoint", expect.objectContaining({ id: "s4" }));

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onAction).toHaveBeenCalledWith("retry_step", expect.objectContaining({ id: "s6" }));

    // aria-live strictly excludes numeric timers/details
    const liveRegion = root.querySelector('span[role="status"][aria-live="polite"]');
    expect(liveRegion).not.toBeNull();
    expect(liveRegion?.textContent).not.toContain("4.2s");
    expect(liveRegion?.textContent).not.toContain("0.4s");
  });

  it("enforces inert + aria-hidden when collapsed and Escape collapses with focus return", () => {
    const parentEscape = vi.fn();
    const steps: ProgressStepItem[] = [
      { id: "1", title: "Inspect document", status: "done" },
      { id: "2", title: "Compile notes", status: "in_progress" },
    ];

    render(
      <div onKeyDown={parentEscape}>
        <LiveProgressChecklist
          mode="execution"
          variant="inline-quiet"
          steps={steps}
          onSelectStep={vi.fn()}
          dataTestId="kbd-checklist"
        />
      </div>,
    );

    const root = screen.getByTestId("kbd-checklist");
    const trigger = root.querySelector(".dt-checklist__trigger") as HTMLButtonElement;
    const fold = root.querySelector(".dt-checklist__fold") as HTMLDivElement;

    expect(fold).toHaveAttribute("data-open", "true");
    expect(fold).toHaveAttribute("aria-hidden", "false");

    // Press Escape inside the fold -> collapses, returns focus to trigger, does NOT bubble to modal parent
    const stepButton = screen.getByText("Inspect document").closest("button") as HTMLButtonElement;
    stepButton.focus();
    fireEvent.keyDown(stepButton, { key: "Escape" });

    expect(root).toHaveAttribute("data-open", "false");
    expect(fold).toHaveAttribute("aria-hidden", "true");
    expect(fold.hasAttribute("inert")).toBe(true);
    expect(document.activeElement).toBe(trigger);
    expect(parentEscape).not.toHaveBeenCalled();
  });

  it("applies 4-guard zero-CLS auto-settle: collapses without downstream content, retires in-place when downstream painted", () => {
    vi.useFakeTimers();
    try {
      const running: ProgressStepItem[] = [
        { id: "1", title: "Search textbook", status: "in_progress" },
      ];
      const done: ProgressStepItem[] = [
        { id: "1", title: "Search textbook", status: "done" },
      ];

      // Case A: no downstream content -> auto-collapses after 700ms settle delay
      const { rerender, unmount } = render(
        <LiveProgressChecklist
          mode="execution"
          variant="inline-quiet"
          steps={running}
          hasDownstreamContent={false}
          dataTestId="settle-a"
        />,
      );
      expect(screen.getByTestId("settle-a")).toHaveAttribute("data-open", "true");

      rerender(
        <LiveProgressChecklist
          mode="execution"
          variant="inline-quiet"
          steps={done}
          hasDownstreamContent={false}
          dataTestId="settle-a"
        />,
      );
      act(() => {
        vi.advanceTimersByTime(750);
      });
      expect(screen.getByTestId("settle-a")).toHaveAttribute("data-open", "false");
      expect(screen.getByTestId("settle-a")).toHaveAttribute("data-retired-inplace", "false");
      unmount();

      // Case B: downstream content painted -> retires in place (Δh = 0, data-open stays true)
      const viewB = render(
        <LiveProgressChecklist
          mode="execution"
          variant="inline-quiet"
          steps={running}
          hasDownstreamContent={true}
          dataTestId="settle-b"
        />,
      );
      viewB.rerender(
        <LiveProgressChecklist
          mode="execution"
          variant="inline-quiet"
          steps={done}
          hasDownstreamContent={true}
          dataTestId="settle-b"
        />,
      );
      act(() => {
        vi.advanceTimersByTime(750);
      });
      expect(screen.getByTestId("settle-b")).toHaveAttribute("data-open", "true");
      expect(screen.getByTestId("settle-b")).toHaveAttribute("data-retired-inplace", "true");
      viewB.unmount();

      // Case C: study mode never auto-collapses
      const viewC = render(
        <LiveProgressChecklist
          mode="study"
          variant="rail-study"
          steps={done}
          hasDownstreamContent={false}
          dataTestId="settle-c"
        />,
      );
      act(() => {
        vi.advanceTimersByTime(1500);
      });
      expect(screen.getByTestId("settle-c")).toHaveAttribute("data-open", "true");
      viewC.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it("normalizes legacy v1 snapshots and translates unknown tools without leaking snake_case", () => {
    const v1 = normalizeChecklistSnapshot({
      version: 1,
      active_step_id: "2",
      steps: [
        { id: "1", title: "Step 1", status: "done" },
        { id: "2", title: "Step 2", status: "waiting_approval", approvalToken: "tok" },
        { id: "3", title: "Step 3", status: "unknown_future_status" },
      ],
    });
    expect(v1).not.toBeNull();
    expect(v1?.version).toBe(1);
    expect(v1?.mode).toBe("execution");
    expect(v1?.activeStepIds).toEqual(["2"]);
    expect(v1?.steps.map((s) => s.status)).toEqual(["done", "waiting_approval", "pending"]);

    const t = (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
    expect(hasHumanToolLabel("read_material")).toBe(true);
    expect(describeTraceTool("read_material", t, { args: { page: 42 } })).toBe("Reading textbook p.42");
    expect(describeTraceTool("completely_unregistered_internal_tool_99", t)).toBe("Running helper step");
  });
});
