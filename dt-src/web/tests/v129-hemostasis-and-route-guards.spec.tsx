import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import VisualizationViewer from "@/components/visualize/VisualizationViewer";
import { PRIMARY_NAV, SECONDARY_NAV } from "@/components/sidebar/nav-entries";
import { Calc300Arena } from "@/features/calc-drill/components/Calc300Arena";
import * as calcDrillApi from "@/features/calc-drill/transport/calc-drill-api";
import { SocraticDrillDrawer } from "@/features/pedagogy/components/SocraticDrillDrawer";
import * as socraticDrillApi from "@/features/pedagogy/transport/socratic-drill-api";
import { FastAskThread } from "@/components/reading/workspace/FastAskThread";
import { WikiPageDrawerView } from "@/features/wiki/components/WikiPageDrawerView";
import * as wikiClient from "@/features/wiki/transport/wiki-client";
import { processMarkdownContent } from "@/lib/latex";
import { maskStreamingUnclosedMath, normalizeMathMarkup } from "@/lib/latex-normalize";
import { canAttemptAutoRepair, runVisualRepairOnce } from "@/lib/visual-self-heal";
import type { VisualizeResult } from "@/lib/visualize-types";
import { writeDataSaverMode } from "@/shared/storage/data-saver";

const mockPush = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  writeDataSaverMode(false);
  mockPush.mockReset();
});

function countAppRouterPages(dir: string): number {
  let count = 0;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      count += countAppRouterPages(full);
    } else if (entry.isFile() && entry.name === "page.tsx") {
      count += 1;
    }
  }
  return count;
}

describe("v1.2.9 P0 hemostasis & global architecture guards", () => {
  it("enforces the 6+2 unified navigation lock and <= 50 App Router pages ceiling", () => {
    expect(PRIMARY_NAV).toHaveLength(6);
    expect(SECONDARY_NAV).toHaveLength(2);
    const appDir = path.resolve(process.cwd(), "app");
    const pageCount = countAppRouterPages(appDir);
    expect(pageCount).toBeGreaterThan(0);
    expect(pageCount).toBeLessThanOrEqual(50);
  });

  it("renders VisualizationViewer in true frameless mode without inner border, Fullscreen button, or code toolbar", () => {
    const svgResult = {
      status: "ok",
      render_type: "svg",
      renderer: { id: "svg", target: "native", native_renderer: "svg" },
      analysis: { chart_type: "geometry" },
      presentation: { title: "正交分解" },
      payload: {
        kind: "svg",
        data: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><line x1="0" y1="30" x2="100" y2="30" /></svg>',
      },
      code: { language: "svg", content: "<svg></svg>" },
      review: { changed: false, review_notes: "" },
    } as unknown as VisualizeResult;

    const { rerender } = render(
      <VisualizationViewer result={svgResult} frameless />,
    );
    const surface = screen.getByTestId("viz-frameless-surface");
    expect(surface.className).toContain("bg-transparent");
    expect(surface.className).not.toContain("border-[var(--border)]");
    expect(screen.queryByRole("button", { name: /Fullscreen|全屏/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Show code|查看代码/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Copy code|复制代码/i })).toBeNull();

    // Non-frameless keeps controls intact
    rerender(<VisualizationViewer result={svgResult} />);
    expect(screen.queryByTestId("viz-frameless-surface")).toBeNull();
    expect(screen.getByRole("button", { name: /Fullscreen|全屏/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Show code|查看代码/i })).toBeInTheDocument();
  });

  it("renders wikilinks cleanly in WikiPageDrawerView without raw [[...]] brackets", async () => {
    vi.spyOn(wikiClient, "fetchWikiPage").mockResolvedValue({
      page_meta: {
        page_key: "subjects/math/limit_def",
        title: "极限定义",
        subject_id: "math",
        kc_id: "limit_def",
        page_kind: "concept",
        updated_at: "2026-12-15T00:00:00Z",
        user_hash: "abc",
      },
      blocks: [
        {
          block_id: "b1",
          title: "先修关联",
          markdown: "需先掌握 [[subjects/math/real_completeness|实数完备性]]。",
        },
      ],
      user_section_md: "参考 [[subjects/math/cauchy_seq|柯西收敛准则]] 对比理解。",
      lint_findings: [],
    } as never);

    render(<WikiPageDrawerView subjectId="math" kcId="limit_def" />);

    const link = await screen.findByRole("link", { name: "实数完备性" });
    expect(link).toHaveAttribute(
      "href",
      "#wiki-link:subjects%2Fmath%2Freal_completeness",
    );
    expect(screen.getByRole("link", { name: "柯西收敛准则" })).toBeInTheDocument();
    expect(screen.queryByText(/\[\[/)).toBeNull();

    fireEvent.click(link);
    expect(mockPush).toHaveBeenCalledWith(
      expect.stringContaining("/notebooks?tab=wiki&kc=real_completeness"),
    );
  });

  it("windows Calc300Arena ALL-domain levels to 30 initially and expands via Load more", async () => {
    const levels = Array.from({ length: 65 }, (_, idx) => ({
      level_no: idx + 1,
      code: `L${idx + 1}`,
      title_zh: `关卡 ${idx + 1}`,
      title_en: `Level ${idx + 1}`,
      difficulty: 1,
      status: "available" as const,
      attempts_count: 0,
      streak: 0,
    }));

    vi.spyOn(calcDrillApi, "fetchCalcCurriculum").mockResolvedValue({
      track: "M1",
      total_levels: 65,
      completed_levels: 0,
      mastered_levels: 0,
      domains: [
        {
          domain_id: "limits",
          title_zh: "极限",
          title_en: "Limits",
          levels,
        },
      ],
    } as never);
    const sessionSpy = vi.spyOn(calcDrillApi, "createCalcSession").mockResolvedValue({
      session_id: "s1",
      track: "M1",
      level_no: 1,
      items: [],
    } as never);

    render(<Calc300Arena />);

    await screen.findByTestId("calc300-level-1");
    await waitFor(() => expect(sessionSpy).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(screen.queryByText(/Generating|正在生成/)).toBeNull(),
    );
    expect(screen.getByTestId("calc300-level-30")).toBeInTheDocument();
    expect(screen.queryByTestId("calc300-level-31")).toBeNull();

    const loadMoreBtn = screen.getByTestId("calc300-load-more-levels");
    expect(loadMoreBtn.textContent).toContain("30/65");
    fireEvent.click(loadMoreBtn);

    expect(screen.getByTestId("calc300-level-60")).toBeInTheDocument();
    expect(screen.queryByTestId("calc300-level-61")).toBeNull();
  });

  it("blocks automatic HTML visual self-heal when Data Saver mode is active", async () => {
    writeDataSaverMode(true);
    expect(canAttemptAutoRepair("v1:data-saver-test")).toBe(false);

    const requestRepair = vi.fn(async () => ({ ok: true }));
    const res = runVisualRepairOnce("v1:data-saver-test", 1, requestRepair);
    expect(res).toBeNull();
    expect(requestRepair).not.toHaveBeenCalled();
  });

  it("masks streaming unclosed \\( and \\[ math tails cleanly without touching closed formulas", () => {
    const partialInline = processMarkdownContent("由极限定义可得 \\( \\lim_{x \\to 0} \\frac{\\sin x}{", {
      isStreaming: true,
    });
    expect(partialInline).not.toContain("\\(");
    expect(partialInline).toContain("…");

    const partialDisplay = processMarkdownContent("推导如下：\n\\[ \\int_0^1 x^2 ", {
      isStreaming: true,
    });
    expect(partialDisplay).not.toContain("\\[");
    expect(partialDisplay).toContain("…");

    const closed = processMarkdownContent("已闭合 \\( x^2 + 1 \\) 与 \\[ a + b = c \\]", {
      isStreaming: true,
    });
    expect(closed).toContain("$x^2 + 1$");
    expect(closed).toContain("a + b = c");

    // SimpleFallback streaming placeholders also mask unclosed \( tails
    const fallbackPreview = normalizeMathMarkup("正在输出 \\( \\alpha + \\beta", {
      inline: "…",
      display: "\n\n…\n\n",
    });
    expect(fallbackPreview).toBe("正在输出 …");
    expect(maskStreamingUnclosedMath("```tex\n\\(unclosed\n```")).toBe("```tex\n\\(unclosed\n```");
  });

  it("wires SocraticDrillDrawer practice_today_variant opt-in and renders same-day isomorphic variant", async () => {
    const optInSpy = vi.spyOn(socraticDrillApi, "optInDrillMemory").mockResolvedValue({
      committed_count: 1,
      entry_ids: [88],
      immediate_practice_ready: true,
      same_day_variant: {
        variant_id: "sameday_d1_i1",
        entry_id: 88,
        question: "【当天同构巩固】不看原文，说明为何除以 sqrt(d_k) 可以稳定方差。",
        hint: "比较缩放前后的点积方差",
        answer: "点积方差随 d_k 线性增长，除以 sqrt(d_k) 后方差恢复为 1。",
      },
    });

    const completedDrill = {
      drill_id: "drill-today-1",
      material_id: "mat-paper",
      material_revision: 1,
      track: "paper" as const,
      page_from: 1,
      page_to: 2,
      status: "completed" as const,
      current_index: 1,
      total_items: 1,
      items: [
        {
          item_id: "item-1",
          index: 0,
          question: "Why divide by sqrt(d_k)?",
          locator: 2,
          followup_count: 0,
          max_followups: 1,
          active_followup_prompt: "",
          resolved: true,
          final_verdict: "misconception" as const,
          blindspot_summary: "Confused mean with variance.",
          evidence_quote: "",
          routed_destination: "none" as const,
          routed_ref_id: "",
        },
      ],
    };

    render(
      <SocraticDrillDrawer
        open
        materialId="mat-paper"
        materialTitle="Attention Paper"
        pageFrom={1}
        pageTo={2}
        initialDrill={completedDrill}
        onClose={vi.fn()}
      />,
    );

    const optInCheck = await screen.findByTestId("socratic-drill-optin-item-1");
    fireEvent.click(optInCheck);
    fireEvent.click(screen.getByTestId("socratic-drill-optin-practice-today"));

    await waitFor(() => {
      expect(optInSpy).toHaveBeenCalledWith(
        "drill-today-1",
        { item_ids: ["item-1"], practice_today_variant: true },
        undefined,
      );
    });

    const variantCard = await screen.findByTestId("socratic-drill-same-day-variant");
    expect(variantCard.textContent).toContain("当天同构巩固");
    expect(variantCard.textContent).toContain("比较缩放前后的点积方差");

    fireEvent.click(screen.getByTestId("socratic-drill-variant-toggle-answer"));
    expect(screen.getByTestId("socratic-drill-variant-answer").textContent).toContain(
      "方差恢复为 1",
    );
  });

  it("renders AnalogyFeedbackStrip inside FastAskThread only when analogyApplied is true", () => {
    const onFeedback = vi.fn();
    const onSwap = vi.fn();
    const onPureMath = vi.fn();

    const baseTurn = {
      id: "fast-1",
      question: "为什么特征向量方向不变？",
      locator: 2,
      answer: "矩阵在特征向量方向上只做伸缩。",
      streaming: false,
      prereqConcepts: [],
      status: "ok" as const,
      selfRating: null,
      analogyApplied: false,
    };

    const { rerender } = render(
      <FastAskThread
        turns={[baseTurn]}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
        onAnalogyFeedback={onFeedback}
        onSwapAnalogy={onSwap}
        onSwitchPureMath={onPureMath}
      />,
    );
    expect(screen.queryByTestId("analogy-feedback-strip")).toBeNull();

    rerender(
      <FastAskThread
        turns={[{ ...baseTurn, analogyApplied: true }]}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
        onAnalogyFeedback={onFeedback}
        onSwapAnalogy={onSwap}
        onSwitchPureMath={onPureMath}
      />,
    );
    expect(screen.getAllByTestId("analogy-feedback-strip")).toHaveLength(1);
    fireEvent.click(screen.getByTestId("analogy-feedback-swap"));
    expect(onFeedback).toHaveBeenCalledWith("swap", expect.objectContaining({ id: "fast-1" }));
    expect(onSwap).toHaveBeenCalledWith(expect.objectContaining({ id: "fast-1" }));
    fireEvent.click(screen.getByTestId("analogy-feedback-pure_math"));
    expect(onPureMath).toHaveBeenCalledWith(expect.objectContaining({ id: "fast-1" }));
  });
});
