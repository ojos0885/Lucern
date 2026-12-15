import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { OperationUsageDetails } from "@/components/common/OperationUsageDetails";
import { InlineVisualCard } from "@/components/visualize/InlineVisualCard";
import { CuratedPacksAndRetentionStrip } from "@/components/learning/practice/CuratedPacksAndRetentionStrip";
import * as practiceExportApi from "@/lib/practice-export-api";
import type { VisualizeResult } from "@/lib/visualize-types";

vi.mock("@/components/visualize/VisualizationViewer", () => ({
  default: ({ visualId }: { visualId?: string }) => (
    <div data-testid={`mock-viewer-${visualId}`}>mock-visual</div>
  ),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("v1.2.9 Module 3 closure UI: comeback 15-card rescue, post-exam mode, frameless SVG, quiet usage", () => {
  it("renders guilt-free 15-card comeback restart and post-exam low-maintenance toggle", async () => {
    vi.spyOn(practiceExportApi, "getRetentionContract").mockResolvedValue({
      min_cards: 5,
      reviewed_today: 0,
      remaining: 5,
      completed: false,
      progress_pct: 0,
      overdue_count: 18,
      due_today_count: 18,
      total_cards: 42,
      backlog_alert: false,
      recommended_spread_days: 3,
      days_since_last_review: 6,
      comeback_gap_detected: true,
      maintenance_mode: "standard",
      desired_retention: 0.9,
      frozen_count: 0,
    });
    vi.spyOn(practiceExportApi, "listCuratedPacks").mockResolvedValue({ packs: [], total: 0 });
    const smoothSpy = vi.spyOn(practiceExportApi, "smoothOverdueBacklog").mockResolvedValue({
      ok: true,
      rescheduled_count: 3,
      kept_today: 15,
      spread_days: 5,
      per_day_counts: { "+1d": 3 },
    });
    const maintSpy = vi.spyOn(practiceExportApi, "setRetentionMaintenanceMode").mockResolvedValue({
      ok: true,
      mode: "post_exam",
      desired_retention: 0.75,
      affected_cards: 42,
    });

    const onStartQuickContract = vi.fn();
    const onChanged = vi.fn();
    render(
      <CuratedPacksAndRetentionStrip
        totalCards={42}
        dueCount={18}
        onStartQuickContract={onStartQuickContract}
        onOpenAnkiImport={vi.fn()}
        onChanged={onChanged}
      />,
    );

    const comebackBtn = await screen.findByTestId("v129-comeback-15-btn");
    fireEvent.click(comebackBtn);
    await waitFor(() => expect(smoothSpy).toHaveBeenCalledTimes(1));
    expect(smoothSpy).toHaveBeenCalledWith(
      expect.objectContaining({ keep_today: 15, spread_days: 5 }),
      undefined,
    );
    expect(onStartQuickContract).toHaveBeenCalledWith(15);

    const postExamBtn = screen.getByTestId("v129-maintenance-post_exam-btn");
    fireEvent.click(postExamBtn);
    await waitFor(() => expect(maintSpy).toHaveBeenCalledTimes(1));
    expect(maintSpy).toHaveBeenCalledWith(
      expect.objectContaining({ mode: "post_exam" }),
      undefined,
    );
  });

  it("renders simple inline SVG visuals in frameless transparent mode while keeping HTML visuals boxed", () => {
    const svgResult = {
      status: "ok",
      render_type: "svg",
      renderer: { native_renderer: "svg" },
      presentation: { title: "正交分解示意图" },
      svg: "<svg></svg>",
    } as unknown as VisualizeResult;

    const { container } = render(
      <InlineVisualCard
        segmentKey="svg_1"
        data={{
          result: svgResult,
          title: "正交分解示意图",
          visualizer: "svg",
          description: "",
          loadingMessages: [],
          streaming: false,
        }}
      />,
    );
    const fig = container.querySelector('[data-testid="inline-visual-card"]');
    expect(fig?.getAttribute("data-frameless-svg")).toBe("true");
    expect(fig?.tagName.toLowerCase()).toBe("figure");
    expect(screen.getByText("正交分解示意图")).toBeInTheDocument();

    cleanup();

    const htmlResult = {
      status: "ok",
      render_type: "html",
      renderer: { native_renderer: "html" },
      presentation: { title: "交互滑块实验" },
      html: "<div></div>",
    } as unknown as VisualizeResult;

    const { container: htmlContainer } = render(
      <InlineVisualCard
        segmentKey="html_1"
        data={{
          result: htmlResult,
          title: "交互滑块实验",
          visualizer: "html",
          description: "",
          loadingMessages: [],
          streaming: false,
        }}
      />,
    );
    const boxed = htmlContainer.querySelector('[data-testid="inline-visual-card"]');
    expect(boxed?.getAttribute("data-frameless-svg")).toBeNull();
    expect(boxed?.tagName.toLowerCase()).toBe("div");
  });

  it("renders quiet token summary strictly inside collapsible OperationUsageDetails", () => {
    render(
      <OperationUsageDetails
        receipt={{
          schema_version: 1,
          operation_id: "op_129",
          task_kind: "reading_quiz",
          status: "completed",
          complete: true,
          pending_calls: 0,
          call_details: [
            {
              call_id: "c1",
              model: "deepseek-v4",
              provider: "siliconflow",
              status: "completed",
              total_tokens: 1200,
              estimated: false,
            },
            {
              call_id: "c2",
              model: "deepseek-v4",
              provider: "siliconflow",
              status: "completed",
              total_tokens: 800,
              estimated: false,
            },
          ],
        }}
      />,
    );
    const quietTotal = screen.getByTestId("operation-usage-quiet-total");
    expect(quietTotal.textContent).toContain("2,000");
    expect(quietTotal.textContent).toContain("2");
  });
});
