import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PedagogyModeSwitch } from "@/components/chat/home/PedagogyModeSwitch";
import { InlineMathEditor } from "@/components/common/math/InlineMathEditor";
import { TurnMicroCheckBar } from "@/features/chat/messages/TurnMicroCheckBar";
import { RuntimeTurnGuardBanner } from "@/features/chat/messages/RuntimeTurnGuardBanner";
import { IsomorphicTransferCard } from "@/components/learning/practice/IsomorphicTransferCard";
import { PracticeImport } from "@/components/learning/practice/PracticeImport";
import { TargetedMicroRemediationCard } from "@/components/learning/practice/TargetedMicroRemediationCard";
import { SubjectiveRubricGradeCard } from "@/components/learning/practice/SubjectiveRubricGradeCard";
import { OneStopCourseBootstrapModal } from "@/components/learning/OneStopCourseBootstrapModal";
import { ExamCheatsheetModal } from "@/components/learning/ExamCheatsheetModal";
import { AnnotationActions } from "@/components/reading/AnnotationActions";
import { ReadingActiveBriefCard } from "@/components/reading/workspace/ReadingActiveBriefCard";
import { WorkedExampleLadderCard } from "@/components/learning/practice/WorkedExampleLadderCard";
import { VideoSlideFilmstrip } from "@/components/reading/workspace/VideoSlideFilmstrip";
import { TurnPostActionBar } from "@/features/chat/messages/TurnPostActionBar";
import { FastTrackPlacementModal } from "@/components/space/learning/FastTrackPlacementModal";

const apiMocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("@/lib/learning-outcomes-api", () => ({
  outcomeRequest: vi.fn().mockResolvedValue({ id: "out_1", title: "Sheet", body: "", kind: "note", revision: 1 }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, unknown>) =>
      values ? `${key}:${JSON.stringify(values)}` : key,
    i18n: { language: "zh" },
  }),
}));

describe("R58 Core Learning Closed-Loop Components", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("fetch", apiMocks.apiFetch);
    localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("retains the document parsing destination when import requires a vision model", async () => {
    apiMocks.apiFetch.mockResolvedValueOnce(Response.json({
      token: "", target: "bank", total: 0, items: [], vision_required: true,
    }));
    render(<PracticeImport onClose={vi.fn()} onImported={vi.fn()} initialTarget="bank" />);
    fireEvent.change(screen.getByTestId("smart-import-textarea"), { target: { value: "Q1. x = ?" } });
    fireEvent.click(screen.getByTestId("smart-import-extract-btn"));
    const link = await screen.findByRole("link", { name: /snip_configure_vision_cta/ });
    expect(link).toHaveAttribute("href", "/settings/document-parsing");
  });

  it("switches pedagogy mode between Direct Explain and Guided Coach", async () => {
    apiMocks.apiFetch.mockImplementation(async (_url: string, init?: RequestInit) => {
      if (init?.method === "PUT") {
        return new Response(init.body as string, { status: 200 });
      }
      return new Response(JSON.stringify({ mode: "direct" }), { status: 200 });
    });

    render(<PedagogyModeSwitch />);
    const coachBtn = screen.getByTestId("pedagogy-mode-coach");
    fireEvent.click(coachBtn);

    await waitFor(() => {
      expect(coachBtn).toHaveAttribute("aria-pressed", "true");
    });
    expect(apiMocks.apiFetch).toHaveBeenCalledWith(
      "/api/question-notebook/practice/pedagogy-mode?dt_workspace=",
      expect.objectContaining({ method: "PUT" }),
    );
  });

  it("generates an in-situ 30s micro-check and auto-queues caught blindspots", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/micro-check/generate")) {
        return new Response(
          JSON.stringify({
            check_id: "mc_test_1",
            blindspot_tag: "换元上下限同步变换",
            question: "若令 t=2x，定积分区间 [0,1] 应变为？",
            options: { A: "[0,2]", B: "[0,1]", C: "[0,1/2]", D: "[-1,1]" },
            locator: 142,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/micro-check/commit")) {
        return new Response(
          JSON.stringify({
            check_id: "mc_test_1",
            is_correct: false,
            correct_answer: "A",
            explanation: "t=2x 在 x=1 时取值为 2 [p.142]。",
            blindspot_tag: "换元上下限同步变换",
            entry_id: 99,
            scheduled_in_days: 0,
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ mode: "direct" }), { status: 200 });
    });

    render(
      <TurnMicroCheckBar
        userPrompt="为什么换元积分算错了？"
        assistantAnswer={"定积分换元必须同步更新积分上下限 [p.142]。".repeat(4)}
        sessionId="sess_1"
        turnId="turn_1"
        locator={142}
      />,
    );

    fireEvent.click(screen.getByTestId("turn-micro-check-trigger"));
    const optB = await screen.findByTestId("micro-check-option-B");
    fireEvent.click(optB);

    const verdict = await screen.findByTestId("micro-check-verdict");
    expect(verdict.textContent).toContain("closedLoop.microCheckCaught");
  });

  it("catches rote-memorization illusion via IsomorphicTransferCard", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/transfer-challenge")) {
        return new Response(
          JSON.stringify({
            challenge_id: "tr_test_1",
            entry_id: 8,
            diagnosis_tag: "互斥与独立混淆",
            diagnosis_detail: "检验是否记住了旧选项字母。",
            question: "设 P(E)=0.3, P(F)=0.4 且 E,F 互斥，则 P(EF) 等于？",
            options: { A: "0.12", B: "0", C: "0.7", D: "0.1" },
            was_original_correct: true,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/transfer-verify")) {
        return new Response(
          JSON.stringify({
            challenge_id: "tr_test_1",
            entry_id: 8,
            passed: false,
            verdict: "illusion_caught",
            correct_answer: "B",
            explanation: "互斥事件交集为空，概率为 0。",
            diagnosis_tag: "互斥与独立混淆",
            scheduled_in_days: 0,
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(<IsomorphicTransferCard entryId={8} userAnswer="B" wasCorrect />);
    fireEvent.click(screen.getByTestId("isomorphic-transfer-trigger"));

    const optA = await screen.findByTestId("transfer-option-A");
    fireEvent.click(optA);

    const banner = await screen.findByTestId("transfer-verdict-banner");
    expect(banner.textContent).toContain("closedLoop.transferVerdictIllusion");
  });

  it("runs 3-minute Mastery Fast-Track Placement and auto-exempts passed objectives", async () => {
    const onApplied = vi.fn();
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/mastery-placement/generate")) {
        return new Response(
          JSON.stringify({
            token: "pl_tok_1",
            path_id: "path_linalg",
            topic_name: "线性代数",
            all_mastered: false,
            questions: [
              {
                item_id: "q_1",
                kp_id: "kp_rank",
                kp_name: "矩阵的秩",
                module_name: "第一章",
                question: "满秩方阵的行列式满足什么条件？",
                options: { A: "不等于0", B: "等于0", C: "恒等于1", D: "小于0" },
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/mastery-placement/submit")) {
        return new Response(
          JSON.stringify({
            path_id: "path_linalg",
            total_tested: 1,
            exempted_count: 1,
            exempted_objective_ids: ["kp_rank"],
            remaining_weak_objectives: [],
            results: [
              {
                item_id: "q_1",
                kp_id: "kp_rank",
                kp_name: "矩阵的秩",
                module_name: "第一章",
                passed: true,
                user_answer: "A",
                correct_answer: "A",
                explanation: "满秩等价于行列式非零。",
              },
            ],
            map: { counts: { mastered: 1, total: 1 }, modules: [] },
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(
      <FastTrackPlacementModal
        pathId="path_linalg"
        open
        onClose={vi.fn()}
        onApplied={onApplied}
      />,
    );

    const choiceA = await screen.findByTestId("placement-q_1-A");
    fireEvent.click(choiceA);
    fireEvent.click(screen.getByTestId("mastery-placement-submit-btn"));

    await waitFor(() => {
      expect(onApplied).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByTestId("mastery-placement-results")).toBeVisible();
  });

  it("supports generative / Feynman micro-check mode and surfaces Mastery sync notice", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/micro-check/generate")) {
        const body = JSON.parse(String(init?.body || "{}"));
        if (body.mode === "generative") {
          return new Response(
            JSON.stringify({
              check_id: "mc_gen_1",
              question_mode: "generative",
              blindspot_tag: "换元上限变换",
              question: "当 x=2 且令 u=x^2 时，变换后的积分上限 u 等于多少？",
              options: {},
              prompt_hint: "输入最终数值",
              locator: 142,
            }),
            { status: 200 },
          );
        }
        return new Response(
          JSON.stringify({
            check_id: "mc_choice_1",
            question_mode: "choice",
            blindspot_tag: "换元上限变换",
            question: "选择上限",
            options: { A: "4", B: "2", C: "1", D: "0" },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/micro-check/commit")) {
        return new Response(
          JSON.stringify({
            check_id: "mc_gen_1",
            question_mode: "generative",
            is_correct: true,
            correct_answer: "4",
            explanation: "u=2^2=4。",
            blindspot_tag: "换元上限变换",
            entry_id: 105,
            scheduled_in_days: 3,
            synced_mastery_kps: ["定积分换元法"],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ mode: "direct" }), { status: 200 });
    });

    render(
      <TurnMicroCheckBar
        assistantAnswer={"定积分换元必须同步更新积分上下限 [p.142]。".repeat(4)}
        materialId="mat_1"
        materialTitle="高等数学"
        locator={142}
      />,
    );

    fireEvent.click(screen.getByTestId("turn-micro-check-trigger"));
    await screen.findByTestId("micro-check-mode-generative");
    fireEvent.click(screen.getByTestId("micro-check-mode-generative"));

    const input = await screen.findByTestId("micro-check-generative-input");
    fireEvent.change(input, { target: { value: "4" } });
    fireEvent.click(screen.getByTestId("micro-check-generative-submit"));

    const verdict = await screen.findByTestId("micro-check-verdict");
    expect(verdict.textContent).toContain("closedLoop.syncedMasteryNotice");
  });

  it("diagnoses broken scratchpad step and renders topological cascade placement summary", async () => {
    const onVerdictChange = vi.fn();
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/diagnose-steps")) {
        return new Response(
          JSON.stringify({
            diag_id: "sd_1",
            entry_id: 8,
            total_steps: 3,
            broken_step_number: 2,
            broken_step_text: "原式 = ∫_0^2 cos(u) du",
            bug_tag: "第2步换元上限未平方",
            diagnosis: "x=2 代入 u=x^2 应得上限 4 而非 2。",
            fix_guide: "将积分上限改为 4。",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/mastery-placement/generate")) {
        return new Response(
          JSON.stringify({
            token: "pl_dag_1",
            path_id: "path_dag",
            topic_name: "线代拓扑",
            all_mastered: false,
            potential_exempted_total: 3,
            questions: [
              {
                item_id: "q_1",
                kp_id: "kp_3",
                kp_name: "正交对角化",
                module_name: "特征值",
                cascaded_count: 2,
                cascaded_names: ["对称矩阵", "特征向量"],
                question: "实对称矩阵不同特征值的特征向量关系是？",
                options: { A: "必正交", B: "必平行", C: "线性相关", D: "相等" },
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/mastery-placement/submit")) {
        return new Response(
          JSON.stringify({
            path_id: "path_dag",
            total_tested: 1,
            direct_passed_count: 1,
            cascaded_exempted_count: 2,
            exempted_count: 3,
            exempted_objective_ids: ["kp_3", "kp_2", "kp_1"],
            remaining_weak_objectives: [],
            results: [
              {
                item_id: "q_1",
                kp_id: "kp_3",
                kp_name: "正交对角化",
                module_name: "特征值",
                passed: true,
                user_answer: "A",
                correct_answer: "A",
                explanation: "实对称矩阵不同特征值对应特征向量正交。",
                cascaded_names: ["对称矩阵", "特征向量"],
              },
            ],
            map: { counts: { mastered: 3, total: 3 }, modules: [] },
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(
      <IsomorphicTransferCard
        entryId={8}
        userAnswer="A"
        wasCorrect
        isRepeatMistake
        onVerdictChange={onVerdictChange}
      />,
    );
    expect(screen.getByTestId("anti-rote-gate-badge")).toBeVisible();
    fireEvent.click(screen.getByTestId("step-slicer-toggle"));
    fireEvent.change(screen.getByTestId("step-slicer-textarea"), {
      target: { value: "u=x^2\n原式 = ∫_0^2 cos(u) du" },
    });
    expect(screen.getByTestId("step-slicer-textarea")).toHaveAccessibleName("closedLoop.stepSlicerPlaceholder");
    fireEvent.click(screen.getByTestId("step-slicer-submit"));
    const stepRes = await screen.findByTestId("step-slicer-result");
    expect(stepRes.textContent).toContain("第2步换元上限未平方");

    render(
      <FastTrackPlacementModal
        pathId="path_dag"
        open
        onClose={vi.fn()}
        onApplied={vi.fn()}
      />,
    );
    expect(await screen.findByTestId("placement-topological-banner")).toBeVisible();
    fireEvent.click(await screen.findByTestId("placement-q_1-A"));
    fireEvent.click(screen.getByTestId("mastery-placement-submit-btn"));
    const resultsBox = await screen.findByTestId("mastery-placement-results");
    expect(resultsBox.textContent).toContain("closedLoop.placementCascadeSummary");
  });

  it("renders inline KaTeX formula chips mixed naturally with text without exposing raw LaTeX delimiters", () => {
    const onChange = vi.fn();
    const onEditFormula = vi.fn();
    render(
      <InlineMathEditor
        value="$e^2$ 是什么"
        onChange={onChange}
        onEditFormula={onEditFormula}
      />,
    );

    const editor = screen.getByTestId("inline-math-rich-editor");
    const chip = editor.querySelector('[data-math-chip="true"]');
    expect(chip).not.toBeNull();
    expect(chip?.getAttribute("data-raw")).toBe("$e^2$");
    expect(editor.textContent).toContain("是什么");
    expect(editor.textContent).not.toContain("$e^2$");

    fireEvent.mouseDown(chip!);
    expect(onEditFormula).toHaveBeenCalledWith({
      latex: "e^2",
      displayMode: false,
      start: 0,
      end: 5,
    });
  });

  it("supports R60 Auto-ZPD pedagogy gear, Smart Question Harvester, and Highlight-to-Card", async () => {
    const onImported = vi.fn();
    apiMocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/import/smart-extract")) {
        return new Response(
          JSON.stringify({
            token: "sh_tok_1",
            target: "mistakes",
            source_label: "Pasted Questions",
            total: 1,
            items: [
              {
                item_id: "hv_1",
                question: "设 $A^T = A$，不同特征值的特征向量关系为？",
                question_type: "single_choice",
                options: { A: "正交", B: "共线" },
                correct_answer: "A",
                explanation: "实对称矩阵不同特征值特征向量正交。",
                tags: ["线性代数"],
                verified_by_solver: true,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/import/smart-commit")) {
        return new Response(
          JSON.stringify({
            imported_count: 1,
            entry_ids: [501],
            target: "mistakes",
            synced_mastery_kps: ["实对称矩阵正交性"],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/annotations/to-card")) {
        return new Response(
          JSON.stringify({
            entry_id: 601,
            question_id: "hlcard:1",
            blindspot_tag: "中值定理条件",
            question: "补全罗尔定理端点条件",
            expected_answer: "f(a)=f(b)",
            locator: 88,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/pedagogy-mode") && init?.method === "PUT") {
        return new Response(init.body as string, { status: 200 });
      }
      return new Response(JSON.stringify({ mode: "auto" }), { status: 200 });
    });

    // 1) Auto-ZPD gear is available in PedagogyModeSwitch
    render(<PedagogyModeSwitch />);
    const autoBtn = screen.getByTestId("pedagogy-mode-auto");
    fireEvent.click(autoBtn);
    await waitFor(() => {
      expect(autoBtn).toHaveAttribute("aria-pressed", "true");
    });

    // 2) Smart Question Harvester extracts and commits questions into Mistakes
    render(<PracticeImport onClose={vi.fn()} onImported={onImported} initialTarget="mistakes" />);
    fireEvent.change(screen.getByTestId("smart-import-textarea"), {
      target: { value: "1. 设 $A^T = A$，不同特征值的特征向量关系为？ A. 正交 B. 共线 答案：A" },
    });
    fireEvent.click(screen.getByTestId("smart-import-extract-btn"));
    expect(await screen.findByTestId("smart-import-preview-list")).toBeVisible();
    fireEvent.click(screen.getByTestId("smart-import-commit-btn"));
    await waitFor(() => {
      expect(onImported).toHaveBeenCalledTimes(1);
    });

    // 3) Reading Highlight-to-Card converts an annotation into a recall card
    render(
      <AnnotationActions
        annotation={{
          annotation_id: "ann_1",
          kind: "highlight",
          color: "yellow",
          locator: 88,
          quote: "罗尔定理要求闭区间连续、开区间可导且两端点函数值相等",
          note: "",
          created_at: 100,
          updated_at: 100,
          rects: [],
          source_anchor: "p.88",
          author: "user",
        }}
        materialId="mat_calc"
        materialTitle="高等数学"
        justSaved
        deleting={false}
        onRemove={vi.fn()}
        onDismiss={vi.fn()}
      />,
    );
    const cardBtn = screen.getByTestId("annotation-to-card-btn");
    fireEvent.click(cardBtn);
    await waitFor(() => {
      expect(cardBtn.textContent).toContain("closedLoop.annotationToCardDone");
    });
  });

  it("supports R61 60s Targeted Micro-Remediation + Inline PDF Source Drawer & 30s One-Stop Course Bootstrapper", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/micro-remediate")) {
        return new Response(
          JSON.stringify({
            entry_id: 42,
            trap_hit: "换元上下限漏变",
            why_wrong: "你选了 B（保留原区间 [0,1]），但令 $t=2x$ 时上限 $x=1$ 必须同步映射为 $t=2$。",
            core_bridge: "定积分换元铁律：换元必换限，新上下限 $t(a), t(b)$ 随内层映射同步更新 [p.142]。",
            has_source: true,
            material_id: "mat_calc_1",
            material_title: "高等数学同济版",
            locator: 142,
            has_formula_garble: true,
            page_image_url: "/api/reading/materials/mat_calc_1/pages/142.png",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/source-snippet")) {
        return new Response(
          JSON.stringify({
            material_id: "mat_calc_1",
            title: "高等数学同济版",
            locator: 142,
            unit_count: 320,
            render_mode: "pdf_page",
            text: "定理 2（定积分换元法）设 $\\varphi(t)$ 单调可导，换元时积分上下限必须同步变换为 $\\alpha,\\beta$。",
            has_formula_garble: true,
            page_image_url: "/api/reading/materials/mat_calc_1/pages/142.png",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/course-bootstrap")) {
        return new Response(
          JSON.stringify({
            path_id: "path_linalg_r61",
            course_title: "线性代数",
            modules_count: 3,
            objectives_count: 6,
            seeded_questions_count: 3,
            mastery_href: "/learning/mastery/path_linalg_r61",
            practice_href: "/learning/practice",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/import/smart-extract")) {
        return new Response(
          JSON.stringify({
            token: "sh_unverified_1",
            target: "bank",
            source_label: "无答案真题卷",
            total: 1,
            items: [
              {
                item_id: "item_u1",
                question: "抽象算子证明题（无标准答案）",
                question_type: "short_answer",
                options: {},
                correct_answer: "利用秩-零度定理证之",
                explanation: "AI 拟定参考思路",
                tags: ["线性映射"],
                page_locator: 1,
                verified_by_solver: false,
                verification_note: "ai_draft_unverified",
              },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    // 1) 60s Targeted Micro-Remediation + Inline PDF Source Drawer (never calls /reference)
    render(<TargetedMicroRemediationCard entryId={42} wrongAnswer="B" workspaceId="w1" />);
    fireEvent.click(screen.getByTestId("micro-remediation-trigger"));
    expect(await screen.findByTestId("micro-remediation-body")).toHaveTextContent("换元上下限漏变");

    fireEvent.click(screen.getByTestId("inline-source-drawer-toggle"));
    const drawer = await screen.findByTestId("inline-source-drawer");
    expect(drawer).toHaveTextContent("closedLoop.remediationGarbleHint");
    expect(drawer.querySelector("img")?.getAttribute("src")).toContain("/pages/142.png");
    expect(
      apiMocks.apiFetch.mock.calls.some(([u]) => String(u).includes("/reference")),
    ).toBe(false);

    // 2) Honest unverified badge in Smart Question Harvester
    render(<PracticeImport onClose={vi.fn()} onImported={vi.fn()} initialTarget="bank" />);
    fireEvent.change(screen.getByTestId("smart-import-textarea"), {
      target: { value: "抽象算子证明题（无标准答案）" },
    });
    fireEvent.click(screen.getByTestId("smart-import-extract-btn"));
    expect(await screen.findByText("closedLoop.smartImportUnverifiedBadge")).toBeInTheDocument();

    // 3) 30-Second One-Stop Course Bootstrapper Modal
    const onClose = vi.fn();
    render(<OneStopCourseBootstrapModal open onClose={onClose} />);
    fireEvent.change(screen.getByTestId("bootstrap-course-input"), {
      target: { value: "线性代数" },
    });
    fireEvent.change(screen.getByTestId("bootstrap-material-textarea"), {
      target: { value: "第1章 行列式与矩阵\n第2章 向量组线性相关性\n第3章 特征值与二次型" },
    });
    fireEvent.click(screen.getByTestId("bootstrap-submit-btn"));
    const donePanel = await screen.findByTestId("bootstrap-done-panel");
    expect(donePanel).toHaveTextContent("closedLoop.bootstrapDoneSummary");
    expect(screen.getByTestId("bootstrap-go-practice").getAttribute("href")).toContain(
      "/learning/practice",
    );
  });

  it("supports R62 Rubric/Handwritten Grader, 1-Click Turn Capture + Pivot Cloak, Video Timestamp Card, and Exam Cheat-Sheet", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/capture-turn-question")) {
        return new Response(
          JSON.stringify({
            entry_id: 702,
            question_id: "turncap:abc",
            blindspot_tag: "实对称矩阵正交性",
            question: "证明实对称矩阵不同特征值对应的特征向量正交",
            practice_href: "/learning/practice?question=702",
            synced_mastery_kps: [],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/annotations/to-card")) {
        return new Response(
          JSON.stringify({
            entry_id: 703,
            question_id: "vidcard:1",
            blindspot_tag: "SVD与特征分解",
            question: "【14:32】SVD 适用矩阵条件？",
            expected_answer: "任意 m×n 矩阵",
            locator: 0,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/exam-cheatsheet")) {
        return new Response(
          JSON.stringify({
            title: "我的个人专属考前 1 页防坑急救单",
            markdown: "# 我的个人专属考前 1 页防坑急救单\n\n1. **换元必换限**",
            habits_count: 1,
            stubborn_count: 3,
            illusions_count: 1,
            weak_kps_count: 2,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/learning-outcomes")) {
        return new Response(
          JSON.stringify({ id: "out_1", title: "急救单", body: "...", kind: "note", revision: 1 }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ mode: "auto" }), { status: 200 });
    });

    // 1) SubjectiveRubricGradeCard renders transcribed handwritten steps + ProcessBench broken step + atomic rubric
    render(
      <SubjectiveRubricGradeCard
        result={{
          entry_id: 88,
          passed: false,
          grading_mode: "multimodal_rubric",
          score_earned: 5,
          score_max: 10,
          score_ratio: 0.5,
          transcribed_steps: ["令 t = 2x", "原式 = \\int_0^1 e^t dt"],
          rubric_items: [
            { criterion: "凑微分 dt = 2dx", points: 5, earned: 5, hit: true, comment: "正确" },
            { criterion: "同步替换上限 [0, 2]", points: 5, earned: 0, hit: false, comment: "遗漏上限替换" },
          ],
          earliest_error_step: 2,
          earliest_error_text: "原式 = \\int_0^1 e^t dt",
          error_category: "premise_misuse",
          bug_tag: "换元上下限漏变",
          feedback_summary: "第 2 步未同步变换上限。",
        }}
      />,
    );
    expect(screen.getByTestId("subjective-rubric-grade-card")).toBeVisible();
    expect(screen.getByTestId("rubric-transcribed-steps")).toHaveTextContent("令 t = 2x");
    expect(screen.getByTestId("rubric-earliest-error")).toHaveTextContent("closedLoop.rubricEarliestError");
    expect(screen.getByTestId("rubric-checklist")).toHaveTextContent("5/5");

    // 2) TurnMicroCheckBar 1-click capture + Pivot-step self-check
    render(
      <TurnMicroCheckBar
        userPrompt="为什么实对称矩阵不同特征值特征向量正交？"
        assistantAnswer={
          "首先写出特征方程 Av1 = λ1 v1 与 Av2 = λ2 v2。核心关键步骤是利用实对称性 A^T = A 对两式两边同时左乘转置并相减，得到 (λ1 - λ2)(v1^T v2) = 0。因为 λ1 ≠ λ2，所以内积 v1^T v2 必为零，从而得证不同特征值对应特征向量彼此正交。"
        }
        sessionId="sess_1"
        materialTitle="线性代数"
        locator={118}
      />,
    );
    fireEvent.click(screen.getByTestId("turn-pedagogy-more-btn"));
    fireEvent.click(screen.getByTestId("capture-turn-mistake-btn"));
    expect(await screen.findByTestId("capture-turn-mistake-done")).toBeVisible();
    fireEvent.click(screen.getByTestId("turn-pedagogy-more-btn"));
    fireEvent.click(screen.getByTestId("pivot-cloak-btn"));
    expect(screen.getByTestId("pivot-cloak-card")).toBeVisible();

    // 3) ExamCheatsheetModal synthesizes 1-page sheet & saves to Learning Outcomes
    render(<ExamCheatsheetModal open onClose={vi.fn()} />);
    expect(await screen.findByTestId("exam-cheatsheet-content")).toHaveTextContent("换元必换限");
    fireEvent.click(screen.getByTestId("cheatsheet-save-outcome-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("cheatsheet-save-outcome-btn")).toHaveTextContent("closedLoop.cheatsheetSaved");
    });
  });

  it("supports R63 TurnPostActionBar deduplication and Orbit ReadingActiveBriefCard + Gate Mistake Capture", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/reading-brief")) {
        return new Response(
          JSON.stringify({
            material_id: "mat_calc_r63",
            material_title: "Calculus Vol. 1",
            locator: 12,
            skeleton: [
              "Anchor: Lagrange MVT connects endpoint secant slope to an interior derivative.",
              "Mechanism: Construct auxiliary function g(x) satisfying Rolle's theorem.",
              "Boundary: Continuity on [a,b] and differentiability on (a,b) are strictly required.",
            ],
            core_formula_and_boundary: "f'(\\xi) = \\frac{f(b)-f(a)}{b-a} on (a,b) when continuous on [a,b].",
            killer_counterexample: "f(x)=|x| on [-1,1] fails differentiability at x=0.",
            gate_question: {
              blindspot_tag: "MVT Boundary",
              question: "Which condition breaks Lagrange MVT for f(x)=|x| on [-1,1]?",
              options: {
                A: "Differentiability at interior point x=0",
                B: "Endpoint continuity",
                C: "Boundedness on [-1,1]",
                D: "Real-valued codomain",
              },
              correct_answer: "A",
              explanation: "f(x)=|x| has a sharp corner at x=0, breaking interior differentiability.",
            },
            has_formula_garble: false,
            vision_used: true,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/capture-turn-question")) {
        return new Response(
          JSON.stringify({
            entry_id: 901,
            question_id: "turncap:r63",
            blindspot_tag: "MVT Boundary",
            question: "Which condition breaks Lagrange MVT for f(x)=|x| on [-1,1]?",
            practice_href: "/learning/practice?question=901",
            synced_mastery_kps: [],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    // 1) The unified footer exposes one micro-check alongside both follow-ups
    const longContent = "A".repeat(160);
    render(<TurnPostActionBar isLastAssistant assistantAnswer={longContent} onSendFollowup={vi.fn()} />);
    expect(screen.getByText("Explain more simply")).toBeVisible();
    expect(screen.getByText("Go deeper")).toBeVisible();
    expect(screen.queryByText("Quick check")).toBeNull();

    // 2) ReadingActiveBriefCard renders 3-sentence skeleton + counterexample + interactive gate & mistake capture
    render(
      <ReadingActiveBriefCard
        materialId="mat_calc_r63"
        materialTitle="Calculus Vol. 1"
        locator={12}
      />,
    );
    fireEvent.click(screen.getByTestId("reading-active-brief-trigger"));
    const card = await screen.findByTestId("reading-active-brief-card");
    expect(card).toHaveTextContent("Lagrange MVT");
    expect(card).toHaveTextContent("f(x)=|x|");
    expect(card).toHaveTextContent("closedLoop.readingBriefVisionBadge");

    // Pick wrong option B -> triggers fail verdict + 1-click Mistake Closed-Loop capture
    fireEvent.click(screen.getByTestId("reading-brief-option-B"));
    expect(await screen.findByTestId("reading-brief-gate-verdict")).toHaveTextContent(
      "reader.guide.compare",
    );
    fireEvent.click(screen.getByTestId("reading-brief-capture-btn"));
    expect(await screen.findByTestId("reading-brief-captured-badge")).toBeVisible();
  });

  it("supports R64 Prerequisite Root-Cause + InteractiveMathLab in MicroRemediation, ScholarPhi/Offline Brief, and VideoSlideFilmstrip Micro-Check", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/micro-remediate")) {
        return new Response(
          JSON.stringify({
            entry_id: 77,
            trap_hit: "Integral Limit Trap",
            why_wrong: "Forgot to transform integration limits after substitution.",
            core_bridge: "Map x in [0, 2] to u = x^2 + 1 in [1, 5].",
            has_source: false,
            material_id: "",
            material_title: "",
            locator: 0,
            has_formula_garble: false,
            page_image_url: "",
            prerequisite_root_cause: {
              path_id: "calc_dag_r64",
              current_kp_id: "kp_ibp",
              current_kp_name: "Integration by Parts",
              prereq_kp_id: "kp_antideriv",
              prereq_kp_name: "Basic Antiderivatives",
              prereq_mastery: 0.25,
              lapses: 3,
              causal_bridge: "Patch Basic Antiderivatives (25% mastery) first.",
              quick_drill_prompt: "Drill basic antiderivatives",
            },
            math_lab: {
              view: { x_min: -2, x_max: 4, y_min: -1, y_max: 6 },
              params: [{ name: "a", label: "a", min: 0.5, max: 2, step: 0.1, initial: 1 }],
              functions: [{ expr: "a*x^2", label: "f(x)=a*x^2", color: "cobalt" }],
              vectors: [],
              integral: { enabled: true, func_index: 0, from: 0, to: 2 },
            },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/reading-brief")) {
        return new Response(
          JSON.stringify({
            material_id: "mat_r64",
            material_title: "Analysis",
            locator: 18,
            skeleton: ["Excerpt 1", "Excerpt 2", "Excerpt 3"],
            core_formula_and_boundary: "f'(xi) = (f(b)-f(a))/(b-a)",
            killer_counterexample: "f(x)=|x|",
            gate_question: {
              blindspot_tag: "MVT",
              question: "Fill blank: ____",
              options: { A: "continuous", B: "x", C: "y", D: "z" },
              correct_answer: "A",
              explanation: "Grounded sentence.",
            },
            page_symbols: [
              {
                symbol: "ξ",
                kind: "symbol",
                definition: "Interior mean-value point",
                first_locator: 4,
                cross_page: true,
              },
            ],
            is_offline_fallback: true,
            extractive_cloze: {
              prompt: "Complete: ____",
              expected_answer: "continuous",
              source_sentence: "f must be continuous.",
              hint: "term",
            },
            has_formula_garble: false,
            vision_used: false,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/slide-micro-check")) {
        return new Response(
          JSON.stringify({
            check_id: "mc_slide_r64",
            question_mode: "choice",
            blindspot_tag: "Symmetric Matrix",
            slide_takeaway: "Distinct eigenvalues of real symmetric matrices have orthogonal eigenvectors.",
            time_label: "02:05",
            timestamp: 125,
            question: "For a real symmetric matrix A, eigenvectors of distinct eigenvalues are:",
            options: { A: "Orthogonal", B: "Collinear", C: "Zero", D: "Complex" },
            material_id: "vid_r64",
            material_title: "Linear Algebra",
            locator: 125,
            vision_used: true,
            solver_verified: true,
            is_offline_fallback: false,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/micro-check/commit")) {
        return new Response(
          JSON.stringify({
            check_id: "mc_slide_r64",
            question_mode: "choice",
            is_correct: false,
            correct_answer: "A",
            explanation: "Real symmetric matrices satisfy A = A^T.",
            blindspot_tag: "Symmetric Matrix",
            entry_id: 505,
            scheduled_in_days: 0,
            synced_mastery_kps: [],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    // 1) TargetedMicroRemediationCard auto-starts on Hypercorrection Trap, shows Prereq Root Cause + InteractiveMathLab
    render(<TargetedMicroRemediationCard entryId={77} wrongAnswer="B" autoStart />);
    expect(await screen.findByTestId("remediation-prereq-root-cause")).toHaveTextContent(
      "Basic Antiderivatives",
    );
    expect(await screen.findByTestId("remediation-math-lab")).toBeVisible();

    // 2) ReadingActiveBriefCard shows ScholarPhi cross-page symbols & honest offline fallback badge
    render(<ReadingActiveBriefCard materialId="mat_r64" materialTitle="Analysis" locator={18} />);
    fireEvent.click(screen.getByTestId("reading-active-brief-trigger"));
    expect(await screen.findByTestId("reading-brief-offline-badge")).toBeVisible();
    expect(await screen.findByTestId("reading-brief-symbols")).toHaveTextContent("Interior mean-value point");

    // 3) VideoSlideFilmstrip 1-click Slide Check -> FSRS mistake capture
    render(
      <VideoSlideFilmstrip
        materialId="vid_r64"
        canExtractLocalVideo
        items={[
          {
            id: "kf_1",
            timestamp: 125,
            time_label: "02:05",
            locator: 125,
            caption: "Symmetric matrix theorem",
            kind: "slide",
            sharpness: 95,
            image_url: null,
          },
        ]}
        activeTime={125}
        canCaptureLive={false}
        onItemsUpdated={vi.fn()}
        onSeek={vi.fn()}
        onCaptureCurrent={vi.fn()}
        onAskSlide={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByTestId("slide-micro-check-btn-kf_1"));
    expect(await screen.findByTestId("video-slide-micro-check-panel")).toHaveTextContent(
      "Distinct eigenvalues",
    );
    fireEvent.click(screen.getByTestId("slide-check-option-B"));
    expect(await screen.findByTestId("video-slide-micro-check-verdict")).toHaveTextContent(
      "closedLoop.slideCheckMissCaptured",
    );
  });

  it("shows Try-First 1-step hint and full-solution escape buttons in default auto mode (R65 P0.3)", async () => {
    apiMocks.apiFetch.mockResolvedValue(
      new Response(JSON.stringify({ mode: "auto" }), { status: 200 }),
    );
    const onPrefill = vi.fn();
    render(
      <TurnMicroCheckBar
        userPrompt="求解定积分 ∫_0^1 x e^x dx"
        assistantAnswer="先想一想分部积分中应该令哪一项作为 u？"
        isLastAssistant
        onPrefillComposer={onPrefill}
      />,
    );
    fireEvent.click(screen.getByTestId("turn-pedagogy-more-btn"));
    const hintBtn = await screen.findByTestId("try-first-hint-btn");
    fireEvent.click(hintBtn);
    expect(onPrefill).toHaveBeenCalledWith("closedLoop.tryFirstHintPrompt");
    fireEvent.click(screen.getByTestId("turn-pedagogy-more-btn"));
    const escapeBtn = await screen.findByTestId("coach-reveal-full-btn");
    fireEvent.click(escapeBtn);
    expect(onPrefill).toHaveBeenCalledWith("closedLoop.revealFullSolutionPrompt");
  });

  it("renders honest Cloze recall input in ReadingActiveBriefCard when offline (R65 P1.2)", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/reading-brief")) {
        return new Response(
          JSON.stringify({
            material_id: "mat_p12",
            material_title: "Real Analysis",
            locator: 9,
            skeleton: ["Excerpt 1", "Excerpt 2"],
            core_formula_and_boundary: "f(x) is continuous on [a,b] and differentiable on (a,b).",
            killer_counterexample: "f(x) = |x| on [-1,1]",
            gate_question: {
              question_mode: "cloze",
              blindspot_tag: "MVT",
              question: "Fill in the missing condition: f(x) must be ____ on [a,b].",
              options: {},
              correct_answer: "continuous",
              expected_answer: "continuous",
              prompt_hint: "Type the missing property",
              explanation: "Lagrange MVT requires continuity on the closed interval.",
            },
            page_symbols: [],
            is_offline_fallback: true,
            extractive_cloze: null,
            has_formula_garble: false,
            vision_used: false,
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(<ReadingActiveBriefCard materialId="mat_p12" materialTitle="Real Analysis" locator={9} />);
    fireEvent.click(screen.getByTestId("reading-active-brief-trigger"));
    const input = await screen.findByTestId("reading-brief-cloze-input");
    fireEvent.change(input, { target: { value: "continuous" } });
    fireEvent.click(screen.getByTestId("reading-brief-cloze-submit"));
    const verdict = await screen.findByTestId("reading-brief-gate-verdict");
    expect(verdict.textContent).toContain("reader.guide.correct");
  });

  it("rejects a fragment of the expected cloze answer (R66 hotfix)", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/reading-brief")) {
        return new Response(
          JSON.stringify({
            material_id: "mat_r66",
            material_title: "Real Analysis",
            locator: 3,
            skeleton: ["Excerpt 1", "Excerpt 2"],
            core_formula_and_boundary: "MVT",
            killer_counterexample: "|x|",
            gate_question: {
              question_mode: "cloze",
              blindspot_tag: "MVT",
              question: "f'(xi) = ____",
              options: {},
              correct_answer: "\\frac{f(b)-f(a)}{b-a}",
              expected_answer: "\\frac{f(b)-f(a)}{b-a}",
              prompt_hint: "",
              explanation: "Lagrange MVT.",
            },
            page_symbols: [],
            is_offline_fallback: true,
            extractive_cloze: null,
            has_formula_garble: false,
            vision_used: false,
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(<ReadingActiveBriefCard materialId="mat_r66" materialTitle="Real Analysis" locator={3} />);
    fireEvent.click(screen.getByTestId("reading-active-brief-trigger"));
    const input = await screen.findByTestId("reading-brief-cloze-input");
    fireEvent.change(input, { target: { value: "frac" } });
    fireEvent.click(screen.getByTestId("reading-brief-cloze-submit"));
    const verdict = await screen.findByTestId("reading-brief-gate-verdict");
    expect(verdict.textContent).toContain("reader.guide.compare");
    expect(verdict.textContent).not.toContain("reader.guide.correct");
  });

  it("grades ReadingActiveBriefCard via unified server commitMicroCheck and surfaces pending_confirmation when LLM-graded (R66 P0.1)", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/reading-brief")) {
        return new Response(
          JSON.stringify({
            material_id: "mat_p01",
            material_title: "Real Analysis",
            locator: 5,
            skeleton: ["Excerpt 1", "Excerpt 2"],
            core_formula_and_boundary: "MVT",
            killer_counterexample: "|x|",
            gate_question: {
              check_id: "mc_rb_p01",
              question_mode: "cloze",
              blindspot_tag: "MVT",
              question: "Explain why continuity on [a,b] is required.",
              options: {},
              correct_answer: "Extreme value theorem requires compactness.",
              expected_answer: "Extreme value theorem requires compactness.",
              prompt_hint: "",
              explanation: "Closed bounded interval ensures max/min.",
            },
            page_symbols: [],
            is_offline_fallback: false,
            extractive_cloze: null,
            has_formula_garble: false,
            vision_used: false,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/micro-check/commit")) {
        return new Response(
          JSON.stringify({
            check_id: "mc_rb_p01",
            question_mode: "cloze",
            is_correct: true,
            correct_answer: "Extreme value theorem requires compactness.",
            explanation: "Closed bounded interval ensures max/min.",
            blindspot_tag: "MVT",
            entry_id: 201,
            scheduled_in_days: 1,
            grading_tier: "llm",
            pending_confirmation: true,
            synced_mastery_kps: [],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(<ReadingActiveBriefCard materialId="mat_p01" materialTitle="Real Analysis" locator={5} />);
    fireEvent.click(screen.getByTestId("reading-active-brief-trigger"));
    const input = await screen.findByTestId("reading-brief-cloze-input");
    fireEvent.change(input, { target: { value: "Because EVT needs a compact interval" } });
    fireEvent.click(screen.getByTestId("reading-brief-cloze-submit"));
    const pendingBadge = await screen.findByTestId("reading-brief-evidence-recorded");
    expect(pendingBadge.textContent).toContain("closedLoop.pendingConfirmationBadge");
    expect((await screen.findByTestId("reading-brief-gate-verdict")).textContent).toContain(
      "closedLoop.pendingConfirmationPass",
    );
  });

  it("renders RuntimeTurnGuardBanner leak folding toggle and tutor self-consistency warning (R66 P0.2)", async () => {
    const onToggle = vi.fn();
    const onPrefill = vi.fn();
    const { rerender } = render(
      <RuntimeTurnGuardBanner
        guard={{
          turn_id: "turn_p02_ui",
          session_id: "sess_p02",
          assistant_message_id: 701,
          pedagogy_mode: "try_first",
          is_first_turn: true,
          student_tried_first: true,
          leaked: true,
          leak_fold_char_offset: 32,
          followup_question: "先试着写出分部积分第一步的 u 与 dv？",
          tutor_consistency: "mismatch",
          student_attempt_graded: true,
          student_attempt_correct: true,
          knowledge_point: "分部积分法",
        }}
        unfolded={false}
        onToggleUnfold={onToggle}
        onPrefillComposer={onPrefill}
      />,
    );

    expect(screen.getByTestId("runtime-leak-fold-card")).toBeVisible();
    expect(screen.getByTestId("runtime-leak-followup").textContent).toContain("u 与 dv");
    expect(screen.getByTestId("tutor-consistency-warning").textContent).toContain(
      "closedLoop.tutorConsistencyWarningTitle",
    );
    expect(screen.getByTestId("student-try-first-graded-badge").textContent).toContain(
      "closedLoop.tryFirstAttemptCorrectBadge",
    );

    fireEvent.click(screen.getByTestId("runtime-leak-try-step-btn"));
    expect(onPrefill).toHaveBeenCalledWith("closedLoop.runtimeLeakTryPrompt");

    fireEvent.click(screen.getByTestId("runtime-leak-unfold-btn"));
    expect(onToggle).toHaveBeenCalledTimes(1);

    rerender(
      <RuntimeTurnGuardBanner
        guard={{
          turn_id: "turn_p02_ui",
          session_id: "sess_p02",
          assistant_message_id: 701,
          pedagogy_mode: "try_first",
          is_first_turn: true,
          student_tried_first: true,
          leaked: true,
          leak_fold_char_offset: 32,
          followup_question: "先试着写出分部积分第一步的 u 与 dv？",
          tutor_consistency: "consistent",
          student_attempt_graded: false,
          student_attempt_correct: null,
          knowledge_point: "分部积分法",
        }}
        unfolded={true}
        onToggleUnfold={onToggle}
      />,
    );
    expect(screen.queryByTestId("runtime-leak-followup")).toBeNull();
    expect(screen.getByTestId("runtime-leak-unfold-btn").textContent).toContain(
      "closedLoop.runtimeLeakHideFullBtn",
    );
  });

  it("drives WorkedExampleLadderCard from completion + self-explanation -> step-down -> independent completion (R66 P1.2 Q15)", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/encoding-ladder/start")) {
        return new Response(
          JSON.stringify({
            ladder_id: "ldr_test_1",
            kc_id: "kc_chain",
            kc_label: "链式法则求导",
            stage: "completion",
            completion_prompt: "补全 $\\sin(3x)$ 的导数：____",
            self_explain_prompt: "为什么必须乘以内层导数 3？",
            independent_prompt: "独立求 $\\sin(5x)$ 的导数",
            fallback_count: 0,
            completed: false,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/encoding-ladder/ldr_test_1/submit")) {
        const body = JSON.parse(String(init?.body || "{}"));
        if (body.step === "completion") {
          return new Response(
            JSON.stringify({
              ladder_id: "ldr_test_1",
              step: "completion",
              passed: true,
              answer_correct: true,
              self_explanation_passed: true,
              self_explanation_feedback: "准确",
              grading_tier: "sympy",
              stage: "independent",
              stepped_down: false,
              fallback_count: 0,
              hint: "",
              feedback: "进入独立题",
              committed_entry_id: null,
              completed: false,
            }),
            { status: 200 },
          );
        }
        if (body.answer === "cos(5x)") {
          return new Response(
            JSON.stringify({
              ladder_id: "ldr_test_1",
              step: "independent",
              passed: false,
              answer_correct: false,
              self_explanation_passed: true,
              self_explanation_feedback: "",
              grading_tier: "sympy",
              stage: "completion",
              stepped_down: true,
              fallback_count: 1,
              hint: "记得乘 5",
              feedback: "已自动降级回半成品支架",
              committed_entry_id: 501,
              completed: false,
            }),
            { status: 200 },
          );
        }
        return new Response(
          JSON.stringify({
            ladder_id: "ldr_test_1",
            step: "independent",
            passed: true,
            answer_correct: true,
            self_explanation_passed: true,
            self_explanation_feedback: "",
            grading_tier: "sympy",
            stage: "completed",
            stepped_down: false,
            fallback_count: 1,
            hint: "",
            feedback: "独立同构题通关",
            committed_entry_id: 501,
            completed: true,
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    });

    render(<WorkedExampleLadderCard kcLabel="链式法则求导" />);
    await screen.findByTestId("ladder-stage-completion");

    fireEvent.change(screen.getByTestId("ladder-completion-input"), {
      target: { value: "3*cos(3*x)" },
    });
    fireEvent.change(screen.getByTestId("ladder-self-explain-input"), {
      target: { value: "根据链式法则必须乘以内层导数系数 3。" },
    });
    fireEvent.click(screen.getByTestId("ladder-submit-completion-btn"));

    await screen.findByTestId("ladder-stage-independent");

    // Miss Step 2 -> triggers automatic step-down back to completion scaffold!
    fireEvent.change(screen.getByTestId("ladder-independent-input"), {
      target: { value: "cos(5x)" },
    });
    fireEvent.click(screen.getByTestId("ladder-submit-independent-btn"));
    expect(await screen.findByTestId("ladder-stepdown-banner")).toBeVisible();
    expect(screen.getByTestId("ladder-stage-completion")).toBeVisible();

    // Pass Step 1 again -> Pass Step 2 -> Completed!
    fireEvent.click(screen.getByTestId("ladder-submit-completion-btn"));
    await screen.findByTestId("ladder-stage-independent");
    fireEvent.change(screen.getByTestId("ladder-independent-input"), {
      target: { value: "5*cos(5*x)" },
    });
    fireEvent.click(screen.getByTestId("ladder-submit-independent-btn"));
    expect(await screen.findByTestId("ladder-completed-banner")).toBeVisible();
  });

  it("routes Eedi misconception-tagged distractor selections directly to TargetedMicroRemediationCard (R66 P2 Q17)", async () => {
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/micro-remediate")) {
        return new Response(
          JSON.stringify({
            entry_id: 77,
            trap_hit: "漏乘内层导数系数",
            why_wrong: "只对外层 sin 求导得到 cos(3x)，漏乘了内层 3x 的导数 3。",
            core_bridge: "复合求导必须遵循链式法则 [f(g(x))]' = f'(g(x))·g'(x)。",
            misconception_code: "chain_rule_missing_inner",
            from_distractor_tag: true,
            has_source: false,
            material_id: "",
            material_title: "",
            locator: 0,
            has_formula_garble: false,
            page_image_url: "",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    });

    render(<TargetedMicroRemediationCard entryId={77} wrongAnswer="B" autoStart />);
    expect(await screen.findByTestId("distractor-misconception-tag-badge")).toBeVisible();
    expect(screen.getByTestId("micro-remediation-body")).toHaveTextContent("漏乘内层导数系数");
    expect(screen.getByTestId("micro-remediation-body")).toHaveTextContent("漏乘了内层 3x");
  });
});
