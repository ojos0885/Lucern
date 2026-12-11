import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { WbChartHeader } from "@/features/whiteboard/charts/WbChartHeader";
import { CausalDependencyTree } from "@/features/whiteboard/charts/CausalDependencyTree";
import { ContrastPairCard } from "@/features/whiteboard/charts/ContrastPairCard";
import { FormulaAnatomyCard } from "@/features/whiteboard/charts/FormulaAnatomyCard";
import { FunctionMicroElement } from "@/features/whiteboard/charts/FunctionMicroElement";
import { KpiComparisonBar } from "@/features/whiteboard/charts/KpiComparisonBar";
import { MatrixGridTransform } from "@/features/whiteboard/charts/MatrixGridTransform";
import { VectorForceDiagram } from "@/features/whiteboard/charts/VectorForceDiagram";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";
import { FastTrackPlacementModal } from "@/components/space/learning/FastTrackPlacementModal";
import { CurriculumPacingDrawer } from "@/components/space/learning/CurriculumPacingDrawer";
import type { KnowledgeMapResponse } from "@/features/pedagogy/transport/knowledge-map-api";

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/lib/closed-loop-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    generateMasteryPlacement: vi.fn().mockResolvedValue({
      token: "tok_1",
      all_mastered: false,
      potential_exempted_total: 12,
      questions: [
        {
          item_id: "q1",
          module_name: "集合",
          kp_name: "子集",
          question: "判断集合关系",
          options: { A: "A", B: "B" },
          cascaded_count: 2,
        },
      ],
    }),
    submitMasteryPlacement: vi.fn(),
  };
});

beforeAll(() => {
  initI18n("zh");
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Track C: WbChartHeader, 7 Charts, 3-Col Tree & Modals", () => {
  it("WbChartHeader.tsx obeys Clean-Boundary & 0 ui-style-audit debt", () => {
    const src = fs.readFileSync(
      path.join(process.cwd(), "features/whiteboard/charts/WbChartHeader.tsx"),
      "utf8",
    );
    expect(src).not.toMatch(/\bdark:/);
    expect(src).not.toMatch(/\btransition-all\b/);
    expect(src).not.toMatch(
      /\b(?:bg|text|border|ring|fill|stroke)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b/,
    );
    expect(src).not.toMatch(/\btext-\[(?:9|10|11)(?:\.\d+)?px\]/);
    expect(src).not.toMatch(/\btext-muted-foreground\/(?:[4-6]\d|7[0-5])\b/);
    expect(src).not.toMatch(/\bas\s+any\b/);
  });

  it("WbChartHeader preserves required testids, interactive marker, and min-width title styling", () => {
    const onExportSvg = vi.fn();
    const onExportPng = vi.fn();
    const onPinHighlight = vi.fn();

    render(
      <WbChartHeader
        title="牛顿第二定律与加速度分量分解"
        subtitle="长标题不应被导出按钮挤压"
        onExportSvg={onExportSvg}
        onExportPng={onExportPng}
        onPinHighlight={onPinHighlight}
      />,
    );

    const header = screen.getByTestId("wb-chart-header");
    const titleEl = screen.getByTestId("wb-chart-header-title");
    expect(titleEl).toHaveTextContent("牛顿第二定律与加速度分量分解");
    expect(titleEl.parentElement?.className).toContain("min-w-[min(100%,200px)]");

    const interactive = header.querySelector('[data-wb-interactive="true"]');
    expect(interactive).not.toBeNull();

    fireEvent.click(screen.getByTestId("wb-chart-export-svg"));
    fireEvent.click(screen.getByTestId("wb-chart-export-png"));
    fireEvent.click(screen.getByTestId("wb-chart-pin-btn"));

    expect(onExportSvg).toHaveBeenCalledTimes(1);
    expect(onExportPng).toHaveBeenCalledTimes(1);
    expect(onPinHighlight).toHaveBeenCalledTimes(1);
  });

  it("all 7 whiteboard chart components render WbChartHeader with preserved data-testids", () => {
    const onPin = vi.fn();
    const views = [
      <FormulaAnatomyCard
        key="f"
        onPinHighlight={onPin}
        spec={{
          kind: "formula_anatomy_card",
          title_zh: "公式卡",
          intuition_one_liner_zh: "核心公式",
          hero_formula_latex: "F=ma",
          symbol_breakdowns: [],
        }}
      />,
      <CausalDependencyTree
        key="c"
        onPinHighlight={onPin}
        spec={{
          kind: "causal_dependency_tree",
          title_zh: "因果树",
          orientation: "top_down",
          nodes: [{ id: "n1", symbol_latex: "x", label_zh: "输入", level: 0, role: "independent" }],
          edges: [],
        }}
      />,
      <ContrastPairCard
        key="p"
        onPinHighlight={onPin}
        spec={{
          kind: "contrast_pair_card",
          title_zh: "对比卡",
          left: { heading: "左", tone: "ok", bullets: ["a"] },
          right: { heading: "右", tone: "risk", bullets: ["b"] },
        }}
      />,
      <FunctionMicroElement
        key="fn"
        onPinHighlight={onPin}
        spec={{
          kind: "function_micro_element",
          title_zh: "函数微图",
          x_range: [-2, 2],
          y_range: [-2, 2],
          curves: [],
          process_steps: [{ label: "步1", description: "说明" }],
        }}
      />,
      <KpiComparisonBar
        key="k"
        onPinHighlight={onPin}
        spec={{
          kind: "kpi_comparison_bar",
          title_zh: "柱状对比",
          bars: [{ label: "A", value: 10 }],
        }}
      />,
      <MatrixGridTransform
        key="m"
        onPinHighlight={onPin}
        spec={{
          kind: "matrix_grid_transform",
          title_zh: "矩阵变换",
          matrix_2x2: [[1, 0], [0, 1]],
          show_unit_square: true,
          basis_labels: ["i", "j"],
        }}
      />,
      <VectorForceDiagram
        key="v"
        onPinHighlight={onPin}
        spec={{
          kind: "vector_force_diagram",
          title_zh: "受力矢量",
          view_box: [320, 220],
          vectors: [{ label: "F", x1: 100, y1: 100, x2: 160, y2: 60, tone: "focal" }],
        }}
      />,
    ];

    for (const view of views) {
      const { unmount } = render(view);
      expect(screen.getByTestId("wb-chart-header")).toBeInTheDocument();
      expect(screen.getByTestId("wb-chart-export-svg")).toBeInTheDocument();
      expect(screen.getByTestId("wb-chart-export-png")).toBeInTheDocument();
      expect(screen.getByTestId("wb-chart-pin-btn")).toBeInTheDocument();
      unmount();
    }
  });

  it("ThreeColPrerequisiteTree deduplicates cross_subject_bridges, strips internal meta, and switches to 2 columns below 900px", () => {
    let resizeCb: ResizeObserverCallback | null = null;
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(cb: ResizeObserverCallback) {
          resizeCb = cb;
        }
        observe() {}
        disconnect() {}
      },
    );

    const data: KnowledgeMapResponse = {
      path_id: "path_h_math",
      source_kind: "stem_atlas_v2",
      subject_id: "h_math",
      title_zh: "高中数学",
      overall_mastery_pct: 10,
      state_summary: { verified: 1, learning: 0, review_due: 0, unseen: 1 },
      current_focus: {
        unit_id: "u01",
        topic_id: "t01",
        sub_kc_id: "h_math.u01.t01.s1",
        reason_zh: "聚焦集合与不等式（科内并行起点 #1）",
      },
      units: [
        {
          unit_id: "u01",
          order: 1,
          layer: 0,
          column_hint: 0,
          name_zh: "第一单元 集合与逻辑（I10）",
          core_literacy_goals_zh: [],
          mandatory_experiments: [],
          prereq_units: [],
          successor_units: [],
          segment_counts: { verified: 1, learning: 0, review_due: 0, unseen: 1 },
          topics: [
            {
              topic_id: "t01",
              unit_id: "u01",
              title_zh: "集合的表示（科内并行起点 #2）",
              textbook_section: "1.1",
              est_minutes: 10,
              prereq_topic_ids: [],
              prereq_badge: "current_focus",
              sub_kcs: [
                {
                  sub_kc_id: "h_math.u01.t01.s1",
                  name_zh: "集合概念（I10）",
                  kp_type: "concept",
                  tier: "A",
                  est_minutes: 10,
                  raw_state: "verified",
                  ui_state: "verified",
                  familiar_progress: 1,
                  prerequisite_ids: [],
                  priority_consolidate: false,
                  fire_implicitly_refreshed: false,
                  whiteboard_ready: true,
                  cross_subject_bridges: [
                    {
                      bridge_id: "b1",
                      source_kc_id: "h_math.u01.t01.s1",
                      target_subject_id: "h_phys",
                      target_subject_name_zh: "高中物理",
                      target_kc_id: "h_phys.u01.t01.s1",
                      target_kc_name_zh: "参考系",
                      relation_zh: "边界条件刻画",
                    },
                    {
                      bridge_id: "b2_dup",
                      source_kc_id: "h_math.u01.t01.s1",
                      target_subject_id: "h_phys",
                      target_subject_name_zh: "高中物理",
                      target_kc_id: "h_phys.u01.t02.s1",
                      target_kc_name_zh: "质点模型",
                      relation_zh: "边界条件刻画",
                    },
                  ],
                },
              ],
            },
          ],
        },
      ],
      star_map_edges: [],
      cross_subject_bridges: [],
    };

    render(<ThreeColPrerequisiteTree data={data} pathId="path_h_math" onViewChange={vi.fn()} />);

    const section = screen.getByTestId("three-col-prereq-tree");
    expect(section.textContent).not.toContain("科内并行起点");
    expect(section.textContent).not.toContain("（I10）");

    // Deduplicated bridges: b1 stays, b2_dup is collapsed
    expect(screen.getByTestId("tree-bridge-pill-b1")).toBeInTheDocument();
    expect(screen.queryByTestId("tree-bridge-pill-b2_dup")).toBeNull();

    // Simulate narrow container (< 900px)
    Object.defineProperty(section, "clientWidth", { configurable: true, value: 780 });
    act(() => {
      if (resizeCb) {
        (resizeCb as ResizeObserverCallback)([], {} as ResizeObserver);
      }
    });
    expect(screen.getByTestId("tree-columns-grid")).toHaveAttribute("data-tree-columns", "2");
  });

  it("FastTrackPlacementModal includes subjectName in title and uses warm semantic hint tokens, while CurriculumPacingDrawer removes duplicate Tier-C toggle", async () => {
    render(
      <FastTrackPlacementModal
        pathId="path_h_math"
        subjectName="高中数学"
        open
        onClose={vi.fn()}
        onApplied={vi.fn()}
      />,
    );
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("高中数学");
    const warmHint = await screen.findByTestId("placement-warm-hint-box");
    expect(warmHint.className).toContain("bg-[var(--warning-surface)]");
    expect(warmHint.className).toContain("text-[var(--warning-foreground)]");

    cleanup();

    render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_h_math"
        subjectId="h_math"
        plan={{
          path_id: "path_h_math",
          subject_id: "h_math",
          week_start: "2026-12-01",
          study_goal: "self_study",
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: null,
          current_school_unit_id: null,
          active_unfolded_tiers: ["A", "B"],
          overdue_cap_applied: false,
          deferred_overdue_count: 0,
          deferred_c_tier_kcs: [],
          burnout_rescheduled: false,
          burnout_notice_zh: "",
          burnout_notice_en: "",
          days: [],
        }}
      />,
    );

    expect(screen.getByTestId("pacing-self-study-tier-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("pacing-tier-c-toggle")).toBeNull();
  });
});
