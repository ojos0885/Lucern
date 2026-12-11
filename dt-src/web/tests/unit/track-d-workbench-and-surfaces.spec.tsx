import React from "react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { TodayReviewCard } from "@/components/learning/TodayReviewCard";
import { Calc300Arena } from "@/features/calc-drill/components/Calc300Arena";
import { CalcWeaknessRadar } from "@/features/calc-drill/components/CalcWeaknessRadar";
import { LabWorkspaceShell } from "@/features/lab/components/LabWorkspaceShell";
import { DiagnosisRadarChart } from "@/features/review/components/DiagnosisRadarChart";
import {
  fetchExamHeatmapOverlay,
  listExamPaperSets,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { QuadrantRoiMatrix } from "@/features/exam-heatmap/components/QuadrantRoiMatrix";
import { QuadrantScatterChart } from "@/features/exam-heatmap/components/QuadrantScatterChart";
import KnowledgeHome from "@/components/knowledge/KnowledgeHome";
import { VideoLearningHub } from "@/components/watching/VideoLearningHub";
import type { KnowledgeBase } from "@/lib/knowledge-helpers";
import type { ModuleMasteryRow } from "@/features/review/transport/review-workbench-api";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  pathname: "/learning/lab",
  search: "",
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  usePathname: () => mocks.pathname,
  useSearchParams: () => new URLSearchParams(mocks.search),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: React.ReactNode;
    [k: string]: unknown;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@/shared/api/client", async (orig) => {
  const actual = await orig<typeof import("@/shared/api/client")>();
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
    requestJson: async (input: unknown, init?: unknown) => {
      const res = (await mocks.apiFetch(input, init)) as Response;
      return res.json();
    },
    apiUrl: (p: string) => p,
  };
});

vi.mock("@/lib/api", async (orig) => {
  const actual = await orig<typeof import("@/lib/api")>();
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
    apiUrl: (p: string) => p,
  };
});

vi.mock("@/hooks/useActiveWorkspaceId", () => ({
  useActiveWorkspaceId: () => "",
}));

vi.mock("@/hooks/useDesktopLearningBrowser", () => ({
  useDesktopLearningBrowser: () => ({ capable: false }),
}));

vi.mock("@/features/knowledge/api/files", () => ({
  listKnowledgeBaseFiles: vi.fn().mockResolvedValue([]),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  listReadingLibraryMaterials: vi.fn().mockResolvedValue({ materials: [] }),
  openOrReuseReadingWorkspace: vi.fn(),
  openVideoStudy: vi.fn(),
}));

vi.mock("@/lib/learning-library", () => ({
  learningLibrary: vi.fn().mockResolvedValue({ items: [], warnings: [] }),
}));

function jsonOk(payload: unknown): Response {
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function setNativeRangeValue(input: HTMLInputElement, value: string): void {
  const descriptor = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  );
  descriptor?.set?.call(input, value);
  fireEvent.input(input, { target: { value } });
  fireEvent.change(input, { target: { value } });
}

let i18nInst: Awaited<ReturnType<typeof initI18n>>;

beforeAll(async () => {
  i18nInst = await initI18n("en");
  vi.stubGlobal("fetch", (...args: unknown[]) => mocks.apiFetch(...args));
});

beforeEach(() => {
  mocks.apiFetch.mockImplementation(async () => jsonOk({}));
});

afterEach(() => {
  cleanup();
  mocks.apiFetch.mockReset();
  mocks.routerPush.mockReset();
  mocks.routerReplace.mockReset();
});

describe("Track D — Review, Calc 300, Lab, Diagnosis, Heatmap & 6 Surfaces", () => {
  it("R5.1 TodayReviewCard demotes solid primary CTA when total_due === 0 and highlights when > 0", async () => {
    mocks.apiFetch.mockResolvedValueOnce(
      jsonOk({
        date: "2026-12-09",
        groups: [
          {
            key: "mistakes",
            due: 0,
            overdue: 0,
            reason: "All caught up",
            estimate_minutes: 0,
            paused: false,
          },
          {
            key: "mastery",
            due: 0,
            overdue: 0,
            reason: "All caught up",
            estimate_minutes: 0,
            paused: false,
          },
        ],
        total_due: 0,
        estimate_minutes: 0,
        minutes_per_question: 2.5,
        next_due_at: null,
      }),
    );

    const { unmount } = render(<TodayReviewCard />);
    const zeroBtn = await screen.findByTestId("today-review-start-daily-btn");
    expect(zeroBtn.className).not.toContain("bg-[var(--primary)]");
    expect(zeroBtn.className).toContain("border-[var(--border)]");
    unmount();

    mocks.apiFetch.mockResolvedValueOnce(
      jsonOk({
        date: "2026-12-09",
        groups: [
          {
            key: "mistakes",
            due: 3,
            overdue: 1,
            reason: "3 items due",
            estimate_minutes: 8,
            paused: false,
          },
        ],
        total_due: 3,
        estimate_minutes: 8,
        minutes_per_question: 2.5,
        next_due_at: null,
      }),
    );

    render(<TodayReviewCard />);
    const activeBtn = await screen.findByTestId("today-review-start-daily-btn");
    expect(activeBtn.className).toContain("bg-[var(--primary)]");
  });

  it("R5.1 Calc300Arena keeps D1-001 badge nowrap, renders centered \\displaystyle limit formula, and formats gradeResult.expected_latex", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/calc-drill/curriculum")) {
        return jsonOk({
          track: "M1",
          total_levels: 1,
          completed_levels: 0,
          mastered_levels: 0,
          domains: [
            {
              domain_id: "limits",
              title_zh: "极限与无穷小",
              title_en: "Limits",
              total_count: 1,
              completed_count: 0,
              levels: [
                {
                  level_no: 1,
                  code: "D1-001",
                  title_zh: "分部积分法与循环移项积分 · e^{ax} sin(bx) 及 f_{Y|X}(y|x)",
                  title_en: "Fundamental Limits (1+kx)^{m/x}",
                  generator_id: "gen_lim_1",
                  atlas_kc_id: "u_calc.u01.t01.s1",
                  difficulty: 1,
                  kaoyan_tracks: ["M1"],
                  status: "available",
                  best_accuracy_pct: null,
                  attempts_count: 0,
                  streak: 0,
                },
              ],
            },
          ],
        });
      }
      if (url.includes("/session")) {
        return jsonOk({
          session_token: "calc_s1",
          track: "M1",
          level_no: 1,
          domain_id: "limits",
          generator_id: "gen_lim_1",
          atlas_kc_id: "u_calc.u01.t01.s1",
          items: [
            {
              item_index: 0,
              seed: 42,
              prompt_zh: "计算下列极限：",
              prompt_latex: "\\lim_{x \\to 0} \\frac{\\sin 3x}{x}",
              input_kind: "expr",
              expected_format_hint_zh: "输入最简分数或整数",
              hint_zh: "使用等价无穷小或第一重要极限。",
            },
          ],
        });
      }
      if (url.includes("/grade")) {
        return jsonOk({
          passed: true,
          correct: true,
          feedback_zh: "计算正确",
          expected_latex: "\\frac{\\pi}{2}",
          next_level: null,
        });
      }
      return jsonOk({});
    });

    render(<Calc300Arena initialTrack="M1" workspaceId="" />);

    await waitFor(() => {
      const badges = screen.getAllByText("D1-001");
      expect(badges.length).toBeGreaterThanOrEqual(2);
      for (const badge of badges) {
        expect(badge.className).toContain("whitespace-nowrap");
        expect(badge.className).toContain("shrink-0");
      }
    });

    const formulaBox = await screen.findByTestId("calc300-prompt-formula");
    expect(formulaBox.className).toContain("justify-center");
    expect(formulaBox.className).toContain("text-center");
    expect(formulaBox.innerHTML).toContain("katex-display");

    fireEvent.change(screen.getByTestId("calc300-answer-input"), {
      target: { value: "pi/2" },
    });
    fireEvent.click(screen.getByTestId("calc300-submit-btn"));
    const expectedBox = await screen.findByTestId("calc300-expected-latex");
    expect(expectedBox).toBeInTheDocument();
    expect(expectedBox.innerHTML).toContain("katex");
    const clonedBody = document.body.cloneNode(true) as HTMLElement;
    for (const katexNode of clonedBody.querySelectorAll(".katex-mathml, .katex-html")) {
      katexNode.remove();
    }
    expect(clonedBody.textContent ?? "").not.toMatch(/\^\{|_\{/);
  });

  it("R5.1 CalcWeaknessRadar expands viewBox margins and preserves full domain labels", async () => {
    await i18nInst.changeLanguage("zh");
    mocks.apiFetch.mockImplementation(async () =>
      jsonOk({
        track: "M1",
        total_attempts: 15,
        overall_accuracy_pct: 61.5,
        weakest_domain_id: "limits",
        top_slips: [],
        recommended_level_nos: [],
        domains: [
          {
            domain_id: "limits",
            title_zh: "极限与无穷小",
            title_en: "Limits",
            accuracy_pct: 42,
            mastery_ratio: 0.42,
            attempts_count: 5,
            recommended_level_no: 1,
            top_misconceptions: [],
          },
          {
            domain_id: "derivs",
            title_zh: "导数与微分",
            title_en: "Derivatives",
            accuracy_pct: 68,
            mastery_ratio: 0.68,
            attempts_count: 6,
            recommended_level_no: 40,
            top_misconceptions: [],
          },
          {
            domain_id: "ints",
            title_zh: "不定积分",
            title_en: "Integrals",
            accuracy_pct: 75,
            mastery_ratio: 0.75,
            attempts_count: 4,
            recommended_level_no: 90,
            top_misconceptions: [],
          },
        ],
      }),
    );

    const { unmount } = render(
      <CalcWeaknessRadar track="M1" workspaceId="" onSelectLevel={vi.fn()} />,
    );

    const svg = await screen.findByTestId("calc-radar-svg");
    expect(svg).toHaveAttribute("viewBox", "0 0 380 284");
    const texts = Array.from(svg.querySelectorAll("text"));
    expect(texts.map((t) => t.textContent)).toContain("极限与无穷小");
    expect(texts.map((t) => t.textContent)).not.toContain("极限与无");
    unmount();
    await act(async () => {
      await i18nInst.changeLanguage("en");
    });
  });

  it("R5.2 LabWorkspaceShell renders single Reset/Ask buttons, hides formula editor initially, removes DAG jargon, and resets modified sliders", () => {
    const onAskTutor = vi.fn();
    render(<LabWorkspaceShell onAskTutor={onAskTutor} />);

    // Only one Reset button and one Ask Tutor button in Math mode
    const resetButtons = screen.getAllByRole("button", { name: /Reset|重置/i });
    expect(resetButtons).toHaveLength(1);
    const askButtons = screen.getAllByRole("button", { name: /Ask|追问/i });
    expect(askButtons).toHaveLength(1);
    expect(screen.queryByTestId("math-lab-ask-btn")).toBeNull();
    expect(screen.getByTestId("lab-shell-ask-btn")).toBeInTheDocument();

    // Formula editor collapsed by default so canvas + sliders fit above fold
    expect(screen.queryByRole("button", { name: /Add slider/i })).toBeNull();

    // Changing a Math Lab slider and clicking the sole Reset button restores initial value
    const mathSliders = Array.from(
      document.querySelectorAll('[data-testid="interactive-math-lab"] input[type="range"]'),
    ).filter((el): el is HTMLInputElement => el instanceof HTMLInputElement);
    expect(mathSliders.length).toBeGreaterThan(0);
    const initialMathVal = mathSliders[0].value;
    const mathMin = Number(mathSliders[0].min || "-5");
    const mathMax = Number(mathSliders[0].max || "5");
    const mathStep = Number(mathSliders[0].step || "0.5");
    const nextMathVal =
      Number(initialMathVal) + mathStep <= mathMax
        ? Number(initialMathVal) + mathStep
        : Math.max(mathMin, Number(initialMathVal) - mathStep);
    setNativeRangeValue(mathSliders[0], String(nextMathVal));
    expect(mathSliders[0].value).toBe(String(nextMathVal));
    fireEvent.click(resetButtons[0]);
    expect(mathSliders[0].value).toBe(initialMathVal);

    // Switch to Reactive STEM Lab mode
    fireEvent.click(screen.getByTestId("lab-tab-reactive"));
    const reactiveShell = screen.getByTestId("reactive-notebook-lab");
    expect(reactiveShell.textContent).not.toContain("DAG");
    expect(reactiveShell.textContent).toMatch(/Live Formula Sync|参数实时联动/);
    expect(screen.queryByTestId("reactive-lab-ask-partner")).toBeNull();
    const reactiveResetButtons = screen.getAllByRole("button", { name: /Reset|重置/i });
    expect(reactiveResetButtons).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /Ask|追问/i })).toHaveLength(1);

    // Changing a Reactive slider and clicking the sole Reset button restores initial value
    const reactiveSliders = Array.from(
      document.querySelectorAll('[data-testid="reactive-notebook-lab"] input[type="range"]'),
    ).filter((el): el is HTMLInputElement => el instanceof HTMLInputElement);
    expect(reactiveSliders.length).toBeGreaterThan(0);
    const initialReactiveVal = reactiveSliders[0].value;
    const minNum = Number(reactiveSliders[0].min || "0");
    const maxNum = Number(reactiveSliders[0].max || "10");
    const stepNum = Number(reactiveSliders[0].step || "1");
    const nextNum =
      Number(initialReactiveVal) + stepNum <= maxNum
        ? Number(initialReactiveVal) + stepNum
        : Math.max(minNum, Number(initialReactiveVal) - stepNum);
    setNativeRangeValue(reactiveSliders[0], String(nextNum));
    expect(reactiveSliders[0].value).toBe(String(nextNum));
    fireEvent.click(reactiveResetButtons[0]);
    expect(reactiveSliders[0].value).toBe(initialReactiveVal);
  });

  it("R5.3 DiagnosisRadarChart renders radar for <= 8 modules and horizontal bar matrix for > 8 modules", () => {
    const makeRows = (count: number): ModuleMasteryRow[] =>
      Array.from({ length: count }, (_, idx) => ({
        module_id: `m_${idx + 1}`,
        name: `Module ${idx + 1}`,
        order: idx + 1,
        total_kcs: 4,
        covered_kcs: 2,
        avg_mastery_pct: 55,
        due_count: 1,
        unresolved_mistakes: 0,
        evidence_counts: {
          independent: 1,
          pending: 0,
          hinted: 0,
          revealed: 0,
          unmastered: 3,
        },
        kcs: [],
      }));

    const { rerender } = render(
      <DiagnosisRadarChart
        modules={makeRows(8)}
        selectedModuleId=""
        onSelectModule={vi.fn()}
      />,
    );
    expect(screen.getByTestId("module-mastery-radar-svg")).toBeInTheDocument();
    expect(screen.queryByTestId("module-bar-fallback")).toBeNull();

    rerender(
      <DiagnosisRadarChart
        modules={makeRows(14)}
        selectedModuleId=""
        onSelectModule={vi.fn()}
      />,
    );
    const barMatrix = screen.getByTestId("module-bar-fallback");
    expect(barMatrix).toBeInTheDocument();
    expect(screen.queryByTestId("module-mastery-radar-svg")).toBeNull();
    expect(
      barMatrix.querySelectorAll("button[data-testid^='bar-fallback-item-']"),
    ).toHaveLength(14);
  });

  it("R5.3 exam-heatmap-api normalizes '*' -> '' and QuadrantRoiMatrix clears stale set_id before calling overlay", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/exam-heatmap/sets")) {
        return jsonOk({ sets: [] });
      }
      if (url.includes("/exam-heatmap/overlay")) {
        return jsonOk({
          scope_kind: "atlas_subject",
          scope_id: "u_calc",
          track: "M1",
          mode: "official_only",
          alpha_official: 0.65,
          unit_heat: {},
          kc_heat: {},
          quadrant_summary: {
            Q1_goldmine: 0,
            Q2_guard: 0,
            Q3_defer: 0,
            Q4_ballast: 0,
            weighted_readiness: 0,
          },
        });
      }
      return jsonOk({});
    });

    await listExamPaperSets({ scope_kind: "atlas_subject", scope_id: "u_calc" }, "*");
    await fetchExamHeatmapOverlay(
      { scope_kind: "atlas_subject", scope_id: "u_calc" },
      "*",
    );

    render(
      <QuadrantRoiMatrix
        subjectId="u_calc"
        workspaceId="*"
        selectedSetId="stale_deleted_set_999"
        onStartTargeted={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("quadrant-roi-empty-card")).toBeInTheDocument();
    });

    // Empty state must not duplicate the Upload Papers button in both toolbar and card
    expect(screen.getByTestId("quadrant-empty-upload-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("heatmap-manage-sets-btn")).toBeNull();

    for (const [calledUrl] of mocks.apiFetch.mock.calls) {
      const s = String(calledUrl);
      expect(s).not.toContain("dt_workspace=*");
      expect(s).not.toContain("dt_workspace=%2A");
      if (s.includes("/exam-heatmap/overlay")) {
        expect(s).not.toContain("stale_deleted_set_999");
      }
    }
  });

  it("R5.3 QuadrantScatterChart keeps zero-progress and top dots safely clear of Q1..Q4 corner labels", () => {
    const { container } = render(
      <QuadrantScatterChart
        kcs={[
          {
            kc_id: "u_calc.u01.t01.s1",
            kc_name: "Zero Progress KC",
            unit_id: "u_calc.u01",
            exam_weight: 0.02,
            heat_level: 1,
            honest_mastery: 0,
            honest_mastery_source_tier: "unseen",
            fsrs_retrievability: 1,
            roi: 0.5,
            quadrant: "Q3_defer",
            official_evidence: [],
            user_evidence: [],
          },
          {
            kc_id: "u_calc.u02.t01.s1",
            kc_name: "Top Corner KC",
            unit_id: "u_calc.u02",
            exam_weight: 1.0,
            heat_level: 4,
            honest_mastery: 0,
            honest_mastery_source_tier: "unseen",
            fsrs_retrievability: 1,
            roi: 1,
            quadrant: "Q1_goldmine",
            official_evidence: [],
            user_evidence: [],
          },
        ]}
        quadrantSummary={{
          Q1_goldmine: 1,
          Q2_guard: 0,
          Q3_defer: 1,
          Q4_ballast: 0,
          weighted_readiness: 0,
        }}
        activeQuadrant={null}
        selectedUnitId={null}
        onToggleQuadrant={vi.fn()}
        onSelectKc={vi.fn()}
      />,
    );

    const bottomDot = container.querySelector(
      "[data-testid='scatter-dot-u_calc.u01.t01.s1']",
    );
    const topDot = container.querySelector(
      "[data-testid='scatter-dot-u_calc.u02.t01.s1']",
    );
    expect(Number(topDot?.getAttribute("cy"))).toBeGreaterThanOrEqual(52);
    expect(Number(bottomDot?.getAttribute("cy"))).toBeLessThanOrEqual(256);
  });

  it("R5.4 KnowledgeHome clamps subject filter pills to <= 6 and keeps <= 1 solid primary CTA", async () => {
    const makeKb = (idx: number, name: string): KnowledgeBase => ({
      id: `account:kb:book_${idx}`,
      name,
      status: "ready",
      statistics: { raw_documents: 1 },
    });
    const kbs: KnowledgeBase[] = [
      makeKb(1, "Calculus I"),
      makeKb(2, "Linear Algebra"),
      makeKb(3, "Probability Theory"),
      makeKb(4, "General Physics"),
      makeKb(5, "Organic Chemistry"),
      makeKb(6, "Cell Biology"),
    ];

    let rendered!: ReturnType<typeof render>;
    await act(async () => {
      rendered = render(
        <KnowledgeHome
          kbs={kbs}
          onOpenKb={vi.fn()}
          onCreate={vi.fn()}
          onQuickImportFiles={vi.fn()}
          onOpenReader={vi.fn()}
          onAskBook={vi.fn()}
          onRepair={vi.fn()}
        />,
      );
      await Promise.resolve();
    });

    const filterButtons = rendered.container.querySelectorAll(
      "[role='group'] button[data-testid^='materials-filter-']",
    );
    expect(filterButtons.length).toBeLessThanOrEqual(6);
    expect(screen.getByTestId("materials-filter-more-btn")).toBeInTheDocument();

    const primaryCtas = Array.from(
      rendered.container.querySelectorAll("button, a"),
    ).filter((el) => el.className.includes("bg-[var(--primary)]"));
    expect(primaryCtas.length).toBeLessThanOrEqual(1);
  });

  it("R5.4 VideoLearningHub uses unified Bilibili / YouTube / local media copy and <= 1 solid primary CTA", async () => {
    let rendered!: ReturnType<typeof render>;
    await act(async () => {
      rendered = render(<VideoLearningHub />);
      await Promise.resolve();
    });

    expect(
      screen.getAllByText(/Bilibili.*YouTube|B站.*YouTube/i).length,
    ).toBeGreaterThanOrEqual(1);
    await waitFor(() => {
      const primaryButtons = Array.from(
        rendered.container.querySelectorAll("button, a"),
      ).filter((el) => el.className.includes("bg-[var(--primary)]"));
      expect(primaryButtons.length).toBeLessThanOrEqual(1);
    });
  });

  it("Clean-Boundary static audit passes across modified Track D source files", () => {
    const webRoot = resolve(__dirname, "../..");
    const filesToCheck = [
      "components/learning/TodayReviewCard.tsx",
      "features/review/components/TodayReviewTab.tsx",
      "components/learning/practice/PracticePage.tsx",
      "features/calc-drill/components/Calc300Arena.tsx",
      "features/calc-drill/components/CalcWeaknessRadar.tsx",
      "components/learning/CockpitResumeAttentionCards.tsx",
      "components/learning/CockpitSmartNextAction.tsx",
      "components/learning/LearningCockpitHero.tsx",
      "components/learning/LearningDashboard.tsx",
      "components/learning/LearningCreateMenu.tsx",
      "features/pedagogy/components/StemAtlasCatalogPanel.tsx",
      "components/visualize/InteractiveMathLab.tsx",
      "components/visualize/ReactiveNotebookLab.tsx",
      "features/lab/components/LabWorkspaceShell.tsx",
      "features/lab/modes/MathLabMode.tsx",
      "features/lab/modes/ReactiveStemMode.tsx",
      "app/(workspace)/learning/lab/page.tsx",
      "features/exam-heatmap/transport/exam-heatmap-api.ts",
      "features/exam-heatmap/components/QuadrantRoiMatrix.tsx",
      "features/exam-heatmap/components/QuadrantScatterChart.tsx",
      "features/review/components/DiagnosisRadarChart.tsx",
      "features/review/components/ReviewSubjectDiagnosisPanel.tsx",
      "components/watching/VideoLearningHub.tsx",
      "components/reading/library/MaterialLibrary.tsx",
      "features/reading-asr/components/LectureAudioImportCard.tsx",
      "components/knowledge/KnowledgeHome.tsx",
      "components/knowledge/TextbookWorkCard.tsx",
      "components/memory/MemoryHub.tsx",
      "components/memory/MemoryBlindspotsCard.tsx",
      "components/memory/MemoryLedgerCard.tsx",
      "components/notebook/NotebookConsole.tsx",
    ];

    for (const rel of filesToCheck) {
      const src = readFileSync(resolve(webRoot, rel), "utf8");
      expect(src, `${rel} must not use dark: prefix`).not.toMatch(/\bdark:/);
      expect(src, `${rel} must not use transition-all`).not.toContain("transition-all");
      expect(src, `${rel} must not use Tailwind raw amber/emerald/red palettes`).not.toMatch(
        /\b(?:bg|text|border)-(?:amber|emerald|rose|red|sky|blue|violet|purple)-\d{2,3}\b/,
      );
      expect(src, `${rel} must not mention DAG`).not.toMatch(/\bDAG\b|DAG 自动联动/);
      expect(src, `${rel} must not use var(--*)/alpha syntax`).not.toMatch(
        /var\(--[a-zA-Z0-9-]+\)\s*\]\//,
      );
    }
    const calcSrc = readFileSync(resolve(webRoot, "features/calc-drill/components/Calc300Arena.tsx"), "utf8");
    expect(calcSrc).not.toMatch(/\bwrapLatex\(/);
  });
});
