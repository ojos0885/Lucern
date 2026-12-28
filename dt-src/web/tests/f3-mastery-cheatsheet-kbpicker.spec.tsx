import React, { useRef, useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MessageSquare } from "lucide-react";

import ChatComposer from "@/components/chat/home/ChatComposer";
import KnowledgeSelector from "@/components/chat/home/KnowledgeSelector";
import { ExamCheatsheetModal } from "@/components/learning/ExamCheatsheetModal";
import { LearningCenterSchedulePanel } from "@/features/pedagogy/components/LearningCenterSchedulePanel";
import type { CapabilityDef } from "@/features/capabilities/presentation";
import type { WeeklyPacingPlanV2Response } from "@/features/pedagogy/transport/knowledge-map-api";
import type { SchemaBuildExamCheatsheetResponse } from "@/contracts/generated/components";
import { clearClientCache } from "@/lib/client-cache";

const closedLoopMocks = vi.hoisted(() => ({
  generateExamCheatsheet: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery/path_j_math",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { defaultValue?: string; count?: number }) => {
      const raw =
        opts && typeof opts === "object" && typeof opts.defaultValue === "string"
          ? opts.defaultValue
          : key;
      if (opts && typeof opts.count === "number") {
        return raw.replace("{{count}}", String(opts.count));
      }
      return raw;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ workspaceId: "", pathname: "/chat" }),
  readWorkspaceDraft: vi.fn().mockResolvedValue(null),
  saveWorkspaceDraft: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("@/lib/closed-loop-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    generateExamCheatsheet: closedLoopMocks.generateExamCheatsheet,
  };
});

vi.mock("@/lib/learning-outcomes-api", () => ({
  outcomeRequest: vi.fn().mockResolvedValue({
    id: "out_f3_1",
    title: "Sheet",
    body: "",
    kind: "note",
    revision: 1,
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => (
    <div data-testid="mock-markdown">{content}</div>
  ),
}));

const activeCap: CapabilityDef = {
  value: "",
  label: "Chat",
  description: "Flexible conversation with any tool",
  icon: MessageSquare,
  allowedTools: [],
};

function ComposerHarness({
  knowledgeBases = [],
  knowledgeBasesLoading,
  knowledgeBasesError,
  onRefreshKnowledgeBases,
}: {
  knowledgeBases?: { name: string }[];
  knowledgeBasesLoading?: boolean;
  knowledgeBasesError?: boolean;
  onRefreshKnowledgeBases?: () => void;
}) {
  const [spaceOpen, setSpaceOpen] = useState(false);
  const composerRef = useRef<HTMLDivElement>(null);
  const capMenuRef = useRef<HTMLDivElement>(null);
  const capBtnRef = useRef<HTMLButtonElement>(null);
  const spaceMenuRef = useRef<HTMLDivElement>(null);
  const spaceBtnRef = useRef<HTMLButtonElement>(null);
  const dragCounter = useRef(0);

  return (
    <ChatComposer
      composerRef={composerRef}
      capMenuRef={capMenuRef}
      capBtnRef={capBtnRef}
      spaceMenuRef={spaceMenuRef}
      spaceBtnRef={spaceBtnRef}
      dragCounter={dragCounter}
      dragging={false}
      capMenuOpen={false}
      spaceMenuOpen={spaceOpen}
      hasMessages={false}
      attachments={[]}
      attachmentError={null}
      activeCap={activeCap}
      knowledgeBases={knowledgeBases}
      knowledgeBasesLoading={knowledgeBasesLoading}
      knowledgeBasesError={knowledgeBasesError}
      onRefreshKnowledgeBases={onRefreshKnowledgeBases}
      llmOptions={[]}
      activeLLMDefault={null}
      llmSelection={null}
      llmOptionsLoading={false}
      llmOptionsError={false}
      selectedNotebookRecords={[]}
      selectedBookReferences={[]}
      selectedHistorySessions={[]}
      selectedAgentSessions={[]}
      selectedQuestionEntries={[]}
      notebookReferenceGroups={[]}
      selectedPersona={null}
      selectedMemoryFiles={[]}
      selectedKnowledgeBases={[]}
      isStreaming={false}
      isVisualizeMode={false}
      capabilityNeedsConfig={false}
      capabilityConfigConfirmed={false}
      onRequestConfigConfirm={() => {}}
      capabilities={[activeCap]}
      onSetCapMenuOpen={() => {}}
      onSetSpaceMenuOpen={setSpaceOpen}
      onToggleKB={() => {}}
      onSelectLLM={() => {}}
      onSelectNotebookPicker={() => {}}
      onSelectBookPicker={() => {}}
      onSelectHistoryPicker={() => {}}
      onSelectQuestionBankPicker={() => {}}
      onSelectPersonaPicker={() => {}}
      onSelectMemoryPicker={() => {}}
      onClearPersona={() => {}}
      onToggleMemoryFile={() => {}}
      onSend={() => {}}
      onRemoveAttachment={() => {}}
      onRemoveHistory={() => {}}
      onRemoveAgent={() => {}}
      onRemoveBookReference={() => {}}
      onRemoveNotebook={() => {}}
      onRemoveQuestion={() => {}}
      onDragEnter={() => {}}
      onDragLeave={() => {}}
      onDragOver={() => {}}
      onDrop={() => {}}
      onPaste={() => {}}
      onAddFiles={() => {}}
      onSelectCapability={() => {}}
      onCancelStreaming={() => {}}
    />
  );
}

function makeSamplePlan(
  studyGoal: WeeklyPacingPlanV2Response["study_goal"] = "self_study",
): WeeklyPacingPlanV2Response {
  return {
    path_id: "path_j_math",
    subject_id: "j_math",
    week_start: "2026-12-01",
    today_iso: "2026-12-05",
    study_goal: studyGoal,
    weekly_minutes_budget: 180,
    study_days_per_week: 5,
    daily_budget_minutes: 36,
    active_unfolded_tiers: ["A"],
    overdue_cap_applied: false,
    deferred_overdue_count: 0,
    burnout_rescheduled: false,
    burnout_notice_zh: "",
    gantt_stages: [
      {
        stage_id: "st1",
        label_zh: "第一阶段：有理数",
        start_date: "2026-12-01",
        end_date: "2026-12-07",
        progress_pct: 60,
        status: "active",
      },
    ],
    days: [
      {
        day_index: 0,
        iso_date: "2026-12-05",
        weekday_slot: "mon",
        is_today: true,
        budget_minutes: 36,
        buckets: {},
        m0_patch_kcs: [],
        new_lesson_kcs: ["j_math.u01.t01.s1"],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        why_scheduled_zh: "巩固正负数与数轴",
        why_scheduled_en: "Practice signed numbers",
        tasks: [
          {
            task_id: "t_jmath_1",
            kp_id: "j_math.u01.t01.s1",
            title_zh: "正负数与数轴",
            bucket: "new_lesson",
            tag_zh: "核心新学",
            est_minutes: 15,
            quadrant: "core_new",
            recommended_action: "learn_whiteboard",
            action_href: "/learning/mastery/path_j_math/sessions/new",
            completed: false,
          },
        ],
      },
    ],
  };
}

describe("Batch F3: KBPicker Loading, 2-Mode Schedule Switcher & Editorial Exam Cheatsheet", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clearClientCache();
  });

  afterEach(() => {
    cleanup();
  });

  // -------------------------------------------------------------------------
  // Hotfix 2 Frontend: KnowledgeSelector + ChatComposer
  // -------------------------------------------------------------------------

  it("KnowledgeSelector shows warm-paper loading skeleton instead of empty state when loading=true", () => {
    render(
      <KnowledgeSelector
        knowledgeBases={[]}
        selected={[]}
        onToggle={() => {}}
        embedded
        loading
      />,
    );

    const skeleton = screen.getByTestId("kb-selector-loading");
    expect(skeleton).toBeInTheDocument();
    expect(skeleton).toHaveAttribute("role", "status");
    expect(screen.queryByText("No knowledge bases available")).toBeNull();
  });

  it("KnowledgeSelector preserves empty state when !loading and renders retry button when error+onRetry", () => {
    const onRetry = vi.fn();
    render(
      <KnowledgeSelector
        knowledgeBases={[]}
        selected={[]}
        onToggle={() => {}}
        embedded
        loading={false}
        error
        onRetry={onRetry}
      />,
    );

    expect(screen.queryByTestId("kb-selector-loading")).toBeNull();
    expect(screen.getByText("No knowledge bases available")).toBeInTheDocument();
    expect(screen.getByText("Create your first knowledge base")).toBeInTheDocument();

    const retryBtn = screen.getByRole("button");
    fireEvent.click(retryBtn);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("ChatComposer propagates knowledgeBasesLoading/error/onRefreshKnowledgeBases to KnowledgeSelector", async () => {
    const onRefresh = vi.fn();
    const view = render(
      <ComposerHarness
        knowledgeBases={[]}
        knowledgeBasesLoading
        knowledgeBasesError={false}
        onRefreshKnowledgeBases={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Resources" }));
    fireEvent.click(screen.getByRole("button", { name: /Knowledge/ }));
    expect(await screen.findByTestId("kb-selector-loading")).toBeInTheDocument();
    expect(screen.queryByText("No knowledge bases available")).toBeNull();

    view.rerender(
      <ComposerHarness
        knowledgeBases={[]}
        knowledgeBasesLoading={false}
        knowledgeBasesError
        onRefreshKnowledgeBases={onRefresh}
      />,
    );

    expect(await screen.findByText("No knowledge bases available")).toBeInTheDocument();
    const retryBtn = screen.getByTestId("kb-selector-retry");
    fireEvent.click(retryBtn);
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  // -------------------------------------------------------------------------
  // Hotfix 4 & 5A: LearningCenterSchedulePanel
  // -------------------------------------------------------------------------

  it("LearningCenterSchedulePanel removes schedule-why-btn/popover and uses 2-mode goal switcher with legacy highlight compat", () => {
    const view = render(
      <LearningCenterSchedulePanel
        pathId="path_j_math"
        initialPlan={makeSamplePlan("sync_class")}
      />,
    );

    // Zero "为什么安排？ >" button or popover anywhere
    expect(screen.queryByTestId("schedule-why-btn-mon")).toBeNull();
    expect(screen.queryByTestId("schedule-why-popover-mon")).toBeNull();
    expect(document.querySelector('[data-testid^="schedule-why-btn-"]')).toBeNull();
    expect(document.querySelector('[data-testid^="schedule-why-popover-"]')).toBeNull();

    // Open tuning drawer
    const tuneBtn = screen.getByTestId("schedule-tune-btn");
    fireEvent.click(tuneBtn);

    const drawer = screen.getByTestId("schedule-tuning-drawer");
    const goalGroup = drawer.querySelector('[role="radiogroup"]');
    expect(goalGroup).not.toBeNull();
    const radios = goalGroup!.querySelectorAll('[role="radio"]');
    expect(radios).toHaveLength(2);
    expect(drawer.textContent).toContain("日常稳步");
    expect(drawer.textContent).toContain("考前冲刺");

    // Legacy study_goal="sync_class" highlights "日常稳步" (first radio)
    expect(screen.getByTestId("schedule-goal-self_study")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("schedule-goal-exam_sprint")).toHaveAttribute("aria-checked", "false");

    // Legacy study_goal="remediate_gaps" also highlights "日常稳步"
    view.rerender(
      <LearningCenterSchedulePanel
        pathId="path_j_math"
        initialPlan={makeSamplePlan("remediate_gaps")}
      />,
    );
    expect(screen.getByTestId("schedule-goal-self_study")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("schedule-goal-exam_sprint")).toHaveAttribute("aria-checked", "false");

    // "exam_sprint" highlights "考前冲刺" and shows distinct 1-line feedback copy
    const selfStudyFeedback = screen.getByTestId("schedule-goal-feedback").textContent || "";
    view.rerender(
      <LearningCenterSchedulePanel
        pathId="path_j_math"
        initialPlan={makeSamplePlan("exam_sprint")}
      />,
    );
    expect(screen.getByTestId("schedule-goal-self_study")).toHaveAttribute("aria-checked", "false");
    expect(screen.getByTestId("schedule-goal-exam_sprint")).toHaveAttribute("aria-checked", "true");
    const sprintFeedback = screen.getByTestId("schedule-goal-feedback").textContent || "";
    expect(sprintFeedback).not.toEqual(selfStudyFeedback);
  });

  // -------------------------------------------------------------------------
  // Hotfix 6: ExamCheatsheetModal (Editorial Warm-Paper + Legacy Fallback)
  // -------------------------------------------------------------------------

  it("ExamCheatsheetModal renders warm-paper 2-col editorial cards when structured fields exist", async () => {
    const structuredSheet: SchemaBuildExamCheatsheetResponse = {
      title: "《初中数学》考前 1 页防坑急救单",
      markdown: "# 《初中数学》考前 1 页防坑急救单\n\n## 一、核心红线",
      habits_count: 0,
      stubborn_count: 0,
      illusions_count: 0,
      weak_kps_count: 2,
      pinned_notes_count: 2,
      subject_id: "j_math",
      metrics: [
        { key: "transfer_rate", label: "变式首次通关率", value: "85%", detail: "n=10" },
        { key: "verified_mastered", label: "独立验证掌握", value: "12 题", detail: "" },
        { key: "delayed_retention", label: "隔日延迟留存", value: "90%", detail: "n=6" },
      ],
      redlines: [
        { title: "分式与根式定义域", prescription: "分母不为零、偶次根号下非负", count: 0, source: "subject_rule" },
        { title: "去绝对值分类讨论", prescription: "先判符号再脱括号", count: 0, source: "subject_rule" },
        { title: "不等式变号法则", prescription: "同乘除负数必反号", count: 0, source: "subject_rule" },
      ],
      formulas_and_mistakes: [
        {
          kind: "formula",
          title: "完全平方公式",
          source_label: "初中数学·整式乘法",
          formula_or_prompt: "$(a \\pm b)^2 = a^2 \\pm 2ab + b^2$",
          key_conclusion: "首平方尾平方，积的二倍放中央",
          pitfall_tip: "切勿漏掉中间项 2ab",
        },
        {
          kind: "formula",
          title: "平方差公式",
          source_label: "初中数学·因式分解",
          formula_or_prompt: "$(a+b)(a-b) = a^2 - b^2$",
          key_conclusion: "同号项平方减去异号项平方",
          pitfall_tip: "注意符号相反项顺序",
        },
      ],
      transfer_traps: [
        { tag: "等腰三角形多解", detail: "未区分顶角与底角导致漏解" },
      ],
      priority_kps: [
        { kp_id: "j_math.u01.t01.s1", title: "绝对值与相反数", tier: "A" },
        { kp_id: "j_math.u02.t01.s1", title: "一元一次方程", tier: "A" },
      ],
    };
    closedLoopMocks.generateExamCheatsheet.mockResolvedValueOnce(structuredSheet);

    render(<ExamCheatsheetModal open onClose={vi.fn()} pathId="path_j_math" />);

    const modal = await screen.findByTestId("exam-cheatsheet-modal");
    const content = await screen.findByTestId("exam-cheatsheet-content");
    expect(modal.innerHTML).toContain("max-w-4xl");
    expect(modal.innerHTML).toContain("#FAF8F5");
    expect(content.innerHTML).toContain("md:grid-cols-2");

    expect(screen.getByTestId("exam-cheatsheet-pinned-badge")).toHaveTextContent("2");
    expect(screen.getByTestId("cheatsheet-metrics-row")).toHaveTextContent("变式首次通关率");
    expect(screen.getByTestId("cheatsheet-metrics-row")).toHaveTextContent("85%");
    expect(screen.getByTestId("cheatsheet-redlines-card")).toHaveTextContent("分式与根式定义域");
    expect(screen.getByTestId("cheatsheet-redlines-card")).toHaveTextContent("分母不为零、偶次根号下非负");
    expect(screen.getByTestId("cheatsheet-traps-card")).toHaveTextContent("等腰三角形多解");
    expect(screen.getByTestId("cheatsheet-traps-card")).toHaveTextContent("未区分顶角与底角导致漏解");
    const formulasCard = screen.getByTestId("cheatsheet-formulas-card");
    expect(formulasCard).toHaveTextContent("完全平方公式");
    expect(formulasCard).toHaveTextContent("初中数学·整式乘法");
    expect(formulasCard).toHaveTextContent("首平方尾平方，积的二倍放中央");
    expect(formulasCard).toHaveTextContent("切勿漏掉中间项 2ab");
    expect(formulasCard.querySelector(".katex")).not.toBeNull();
    const priority = screen.getByTestId("cheatsheet-priority-kps");
    expect(priority).toHaveTextContent("绝对值与相反数");
    const link = screen.getByRole("link", { name: /绝对值与相反数/ });
    const dest = new URL(link.getAttribute("href")!, "http://localhost");
    expect(dest.pathname).toBe("/learning/mastery/path_j_math/sessions");
    expect(Object.fromEntries(dest.searchParams)).toMatchObject({
      mode: "study",
      stage: "practice",
      kc: "j_math.u01.t01.s1",
    });
    expect(link).toHaveClass("dt-cheatsheet-no-print");
    expect(screen.getByText("绝对值与相反数").closest(".dt-cheatsheet-no-print")).toBeNull();
    expect(screen.getByTestId("cheatsheet-copy-btn")).toBeInTheDocument();
    expect(screen.getByTestId("cheatsheet-print-a4-btn")).toBeInTheDocument();
    expect(screen.getByTestId("cheatsheet-save-outcome-btn")).toBeInTheDocument();
  });

  it("prints only the active sheet after math fonts are ready and closes with Escape", async () => {
    closedLoopMocks.generateExamCheatsheet.mockResolvedValueOnce({
      title: "高数考前急救单",
      markdown: "分部积分",
      formulas_and_mistakes: [
        {
          title: "分部积分与定积分对称性",
          kind: "formula",
          formula_or_prompt: String.raw`$\displaystyle\int u\,dv = uv - \int v\,du$`,
        },
      ],
    });
    const onClose = vi.fn();
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    const fonts = Object.getOwnPropertyDescriptor(document, "fonts");
    let ready!: () => void;
    const pending = new Promise<void>((resolve) => { ready = resolve; });
    Object.defineProperty(document, "fonts", { configurable: true, value: { ready: pending } });
    try {
      render(<ExamCheatsheetModal open onClose={onClose} pathId="print_calc" />);
      const card = await screen.findByTestId("cheatsheet-formulas-card");
      expect(card.querySelector(".katex-html")?.textContent?.match(/∫/g)).toHaveLength(2);
      expect(card.querySelector(".katex-error")).toBeNull();
      const layer = screen.getByTestId("exam-cheatsheet-modal");
      expect(layer.parentElement).toBe(document.body);
      fireEvent.click(screen.getByTestId("cheatsheet-print-a4-btn"));
      expect(print).not.toHaveBeenCalled();
      await act(async () => { ready(); });
      await waitFor(() => expect(print).toHaveBeenCalledTimes(1));
      fireEvent.keyDown(document, { key: "Escape" });
      expect(onClose).toHaveBeenCalledTimes(1);
    } finally {
      print.mockRestore();
      if (fonts) Object.defineProperty(document, "fonts", fonts);
      else Reflect.deleteProperty(document, "fonts");
    }
  });

  it("ExamCheatsheetModal seamlessly falls back to <Markdown /> when structured fields are absent", async () => {
    closedLoopMocks.generateExamCheatsheet.mockResolvedValueOnce({
      title: "Legacy Sheet",
      markdown: "## Key Legacy Formula\n换元必换限",
      habits_count: 1,
      stubborn_count: 0,
      illusions_count: 0,
      weak_kps_count: 1,
    });

    render(<ExamCheatsheetModal open onClose={vi.fn()} pathId="path_legacy" />);

    const content = await screen.findByTestId("exam-cheatsheet-content");
    expect(content).toHaveTextContent("换元必换限");
    expect(screen.getByTestId("mock-markdown")).toHaveTextContent("Key Legacy Formula");
  });
});
