import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  classifyMaterialCategory,
  MaterialLibraryPage,
} from "@/components/reading/library/MaterialLibrary";
import { AddMaterialsDialog } from "@/components/reading/library/AddMaterialsDialog";
import { SymPyIsomorphicVariantPanel } from "@/components/learning/practice/SymPyIsomorphicVariantPanel";
import { WorkedExampleLadderCard } from "@/components/learning/practice/WorkedExampleLadderCard";
import { ChoiceAnswer } from "@/components/learning/practice/session/ChoiceAnswer";
import { ReviewRatings } from "@/components/learning/practice/session/ReviewRatings";
import {
  displayPracticeMaterialTitle,
  filterDisplayCategories,
  inferClientAssessmentModality,
  sanitizePracticeExplanation,
  sanitizePracticeSourceLabel,
  splitInlineChoiceOptions,
} from "@/lib/practice-source-clean";

const mocks = vi.hoisted(() => ({
  learningLibrary: vi.fn(),
  uploadMaterial: vi.fn(),
  checkReadingDuplicates: vi.fn(),
  requestIsomorphicVariant: vi.fn(),
  startEncodingLadder: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  notify: vi.fn(),
  searchParams: new URLSearchParams(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: mocks.routerPush,
    replace: mocks.routerReplace,
  }),
  usePathname: () => "/learning/reading/materials",
  useSearchParams: () => mocks.searchParams,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && typeof opts === "object" && "defaultValue" in opts && Object.keys(opts).length === 1
        ? String(opts.defaultValue)
        : opts
          ? `${key}:${JSON.stringify(opts)}`
          : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/learning-library", () => ({
  learningLibrary: (...args: unknown[]) => mocks.learningLibrary(...args),
  libraryItemKey: (row: { material_id?: string }, fallback?: string) =>
    row.material_id || fallback || "k",
  readCachedLearningLibrary: () => undefined,
  invalidateLearningLibraryCache: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ default_textbook_target: "" }),
  }),
  apiUrl: (p: string) => p,
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("@/lib/reading-api", () => ({
  uploadMaterial: (...args: unknown[]) => mocks.uploadMaterial(...args),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  addReadingWorkspaceMaterial: vi.fn(),
  checkReadingDuplicates: (...args: unknown[]) => mocks.checkReadingDuplicates(...args),
  createReadingWorkspace: vi.fn(),
  importReadingUrls: vi.fn(),
  listReadingLibraryMaterials: vi.fn().mockResolvedValue({ materials: [], counts: null }),
  openVideoStudy: vi.fn(),
  readingContentId: vi.fn().mockResolvedValue("hash_abc123"),
  retryReadingMaterial: vi.fn(),
}));

vi.mock("@/lib/practice-api", () => ({
  requestIsomorphicVariant: (...args: unknown[]) => mocks.requestIsomorphicVariant(...args),
  gradeRecallDraft: vi.fn().mockResolvedValue({ verdict: "undetermined", matched_key: null }),
}));

vi.mock("@/lib/closed-loop-api", () => ({
  startEncodingLadder: (...args: unknown[]) => mocks.startEncodingLadder(...args),
  submitEncodingLadderStep: vi.fn(),
}));

vi.mock("@/components/common/math/MathRecallField", () => ({
  MathRecallField: () => <div data-testid="mock-math-recall-field" />,
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="md-render">{content}</div>,
}));

vi.mock("@/components/chat/home/onboarding/QuickPdfDropEntry", () => ({
  QuickPdfDropEntry: () => null,
}));

vi.mock("@/components/reading/library/LibraryShell", () => ({
  LibraryShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

vi.mock("@/components/reading/library/AssignDialog", () => ({
  AssignDialog: () => null,
}));

vi.mock("@/components/reading/library/LibraryDeleteDialogs", () => ({
  DeleteMaterialDialog: () => null,
}));

describe("Stage 2/3/4 Overhaul Frontend Verification", () => {
  beforeEach(() => {
    mocks.learningLibrary.mockReset();
    mocks.uploadMaterial.mockReset();
    mocks.checkReadingDuplicates.mockReset();
    mocks.requestIsomorphicVariant.mockReset();
    mocks.startEncodingLadder.mockReset();
    mocks.routerPush.mockReset();
    mocks.routerReplace.mockReset();
    mocks.notify.mockReset();
    mocks.searchParams = new URLSearchParams();
    mocks.checkReadingDuplicates.mockResolvedValue([]);
    mocks.uploadMaterial.mockResolvedValue({ material_id: "m_uploaded" });
  });

  afterEach(() => {
    cleanup();
  });

  it("classifyMaterialCategory classifies PDFs as textbook and videos as video without a paper branch", () => {
    expect(
      classifyMaterialCategory({
        material_id: "e09f3477f1ebcf5a",
        material_kind: "general",
        classification_source: "auto",
        title: "概率论与数理统计(浙大四版)",
        filename: "概率论与数理统计(浙大四版).pdf",
        unit_count: 424,
        collections: [{ workspace_id: "ws1", title: "论文精读合集" }],
      } as never),
    ).toBe("textbook");

    expect(
      classifyMaterialCategory({
        material_id: "m_vid_1",
        material_kind: "general",
        render_mode: "video",
        title: "Lecture 01",
      } as never),
    ).toBe("video");
  });

  it("SymPyIsomorphicVariantPanel renders clickable A/B/C/D radio cards for non-STEM MCQ and never shows STEM copy or empty colon", async () => {
    // 1) Initial load returns legacy glued inline options to test self-healing parser + clickable cards
    mocks.requestIsomorphicVariant
      .mockResolvedValueOnce({
        entry_id: 910634,
        variant_id: "v_analogy",
        status: "ready",
        isomorphic_variant: true,
        verification_badge: "blind_solver_saquet",
        verified_by: "blind_solver_saquet",
        assessment_modality: "verbal_reasoning",
        question_mode: "choice",
        question:
          "长期干旱 对于 （    ） 相当于 （    ） 对于 冰川融化\n依次填入括号中最恰当的是：\nA. 土壤肥沃；全球变暖\nB. 土地龟裂；全球变暖\nC. 土地龟裂；板块运动\nD. 农作物增产；全球变暖",
        options: {},
        misconception_code: "analogy_relation_mismatch",
        misconception_tag: "逻辑关系类型误判",
        hint: "",
        bridge: "",
      })
      .mockResolvedValueOnce({
        entry_id: 910634,
        variant_id: "v_analogy",
        status: "ready",
        isomorphic_variant: true,
        verification_badge: "blind_solver_saquet",
        verified_by: "blind_solver_saquet",
        assessment_modality: "verbal_reasoning",
        question_mode: "choice",
        question: "长期干旱 对于 （    ） 相当于 （    ） 对于 冰川融化\n依次填入括号中最恰当的是：",
        options: {
          A: "土壤肥沃；全球变暖",
          B: "土地龟裂；全球变暖",
          C: "土地龟裂；板块运动",
          D: "农作物增产；全球变暖",
        },
        misconception_code: "analogy_relation_mismatch",
        misconception_tag: "逻辑关系类型误判",
        hint: "先判断前后词项的因果方向。",
        bridge: "",
        explanation: "",
        selected_option: "A",
        wrong_option_reason: "选项 A 中“长期干旱”不会导致“土壤肥沃”，逻辑关系相反。",
        graded: {
          correct: false,
          reason: "choice_exact",
          matched_trap: false,
          clears_misconception_alert: false,
        },
      });

    render(
      <SymPyIsomorphicVariantPanel
        entryId={910634}
        assessmentModality="verbal_reasoning"
        language="zh"
      />,
    );

    fireEvent.click(screen.getByTestId("isomorphic-variant-trigger"));

    const optA = await screen.findByTestId("isomorphic-option-A");
    expect(optA).toHaveAttribute("role", "radio");
    expect(screen.getByTestId("isomorphic-option-D")).toBeInTheDocument();
    expect(screen.queryByTestId("isomorphic-variant-input")).toBeNull();
    expect(screen.getByTestId("isomorphic-variant-reroll").textContent).toContain(
      "synergy.isomorphicNextVariant",
    );
    expect(screen.getByTestId("isomorphic-variant-card").textContent).not.toContain("SymPy");

    fireEvent.click(optA);
    fireEvent.click(screen.getByTestId("isomorphic-variant-submit"));

    const verdict = await screen.findByTestId("isomorphic-variant-verdict");
    expect(verdict.textContent).toContain("synergy.isomorphicChoiceMismatchOption");
    expect(verdict.textContent).toContain("长期干旱");
    expect(verdict.textContent).not.toContain("符号结果尚未等价");
    expect(verdict.textContent?.trim().endsWith("：")).toBe(false);
  });

  it("practice-source-clean strips internal dataset identifiers, qid suffixes, and slug tags cleanly", () => {
    const rawExplanation =
      "D项：因果对应一致，当选。\n\n来源 GongkaoNaoku · 2026年国家公务员录用考试《行测》题（副省级网友回忆版） · qid 19526255";
    const { body, sourceLabel } = sanitizePracticeExplanation(rawExplanation);
    expect(body).toBe("D项：因果对应一致，当选。");
    expect(sourceLabel).toBe("2026年国家公务员录用考试《行测》题（副省级网友回忆版）");
    expect(sanitizePracticeSourceLabel("GongkaoNaoku.json")).toBe("");
    expect(displayPracticeMaterialTitle("GongkaoNaoku.json", rawExplanation, "Practice")).toBe(
      "2026年国家公务员录用考试《行测》题（副省级网友回忆版）",
    );

    const filtered = filterDisplayCategories([
      { id: 1, name: "GongkaoNaoku" },
      { id: 2, name: "判断推理" },
      { id: 3, name: "kaogong-shuati" },
    ]);
    expect(filtered.map((c) => c.name)).toEqual(["判断推理"]);

    const split = splitInlineChoiceOptions("题干： A. 一 B. 二 C. 三 D. 四");
    expect(split.stem).toBe("题干：");
    expect(split.options).toEqual({ A: "一", B: "二", C: "三", D: "四" });

    // Fallback slug sanitization
    expect(displayPracticeMaterialTitle("GongkaoNaoku.json", "", "kaogong-shuati.json")).toBe("");

    // Parenthesized, CJK-parenthesized, and dense semicolon inline options
    expect(splitInlineChoiceOptions("选择： (A) 甲 (B) 乙 (C) 丙 (D) 丁").options).toEqual({
      A: "甲",
      B: "乙",
      C: "丙",
      D: "丁",
    });
    expect(splitInlineChoiceOptions("填空： （A）苹果 （B）香蕉 （C）橘子 （D）西瓜").options).toEqual({
      A: "苹果",
      B: "香蕉",
      C: "橘子",
      D: "西瓜",
    });
    expect(splitInlineChoiceOptions("下列说法正确的是：A.苹果；B.香蕉；C.橘子；D.西瓜").options).toEqual({
      A: "苹果",
      B: "香蕉",
      C: "橘子",
      D: "西瓜",
    });

    // Geometry prose must NOT be falsely split into options
    const geom = "已知三角形顶点 A. 线段AB长为3，过点 B. 作垂线交边 C. 于点 D. 求面积。";
    expect(splitInlineChoiceOptions(geom)).toEqual({ stem: geom, options: {} });

    // Gongkao quantitative / general exam MCQs route to exam_mcq, not verbal_reasoning or stem_symbolic
    expect(
      inferClientAssessmentModality({
        question: "某工厂甲乙两车间共有工人180人，调出20人后是乙车间的2倍，问原甲车间有多少人？",
        options: { A: "120", B: "130", C: "140", D: "150" },
        question_type: "single_choice",
        material_title: "GongkaoNaoku.json",
        categories: [{ name: "GongkaoNaoku" }, { name: "数量关系" }],
      }),
    ).toBe("exam_mcq");
  });

  it("P1-04 opens a whole-page drop in the upload dialog without loading the audio editor", async () => {
    mocks.learningLibrary.mockResolvedValue({ items: [] });
    render(<MaterialLibraryPage />);
    const area = screen.getByTestId("library-drop-area");
    expect(area.querySelector('input[type="file"]')).toBeNull();
    const file = new File(["%PDF-1.4 sample"], "new-textbook.pdf", { type: "application/pdf" });
    fireEvent.drop(area, { dataTransfer: { files: [file] } });
    expect(await screen.findByRole("dialog")).toHaveTextContent("new-textbook.pdf");
    expect(screen.queryByTestId("lecture-audio-import-card")).toBeNull();
  });

  it("P1-04 separates a failed initial request from an empty category", async () => {
    mocks.learningLibrary.mockRejectedValueOnce(new Error("shelf unavailable"))
      .mockResolvedValue({ items: [] });
    render(<MaterialLibraryPage />);
    expect(await screen.findByText("shelf unavailable")).toBeVisible();
    expect(screen.queryByText("Everything you upload shows up here.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Everything you upload shows up here.")).toBeVisible();
    fireEvent.click(screen.getByTestId("material-category-video"));
    expect(screen.getByText("Nothing matches that.")).toBeVisible();
  });

  it("MaterialLibrary dismisses row menu on Escape and renders mobile badge", async () => {
    mocks.learningLibrary.mockImplementation(async (kind: string) => {
      if (kind === "materials") {
        return {
          items: [
            {
              material_id: "4aa8935dfacaf6ae",
              content_id: "4aa8935dfacaf6ae",
              filename: "C1_Probability_Textbook.pdf",
              title: "Probability Textbook",
              source_kind: "file",
              source_url: "",
              mime: "application/pdf",
              render_mode: "pdf",
              cover_url: "",
              duration_seconds: 0,
              status: "ready",
              progress: 100,
              error_code: "",
              error_detail: "",
              created_at: 1700000000,
              updated_at: 1700000000,
              last_opened_at: 0,
              unit_count: 14,
              material_kind: "general",
              classification_source: "auto",
              collections: [],
            },
          ],
        };
      }
      return { items: [] };
    });

    render(<MaterialLibraryPage />);

    expect(
      await screen.findByTestId("material-category-badge-mobile-4aa8935dfacaf6ae"),
    ).toBeInTheDocument();

    // Row menu opens with named z-popover layer (no raw z-[80]) and closes cleanly on Escape
    fireEvent.click(screen.getByLabelText("Material menu"));
    await waitFor(() => {
      const panel = document.querySelector('[data-material-row-menu="panel"]');
      expect(panel).not.toBeNull();
      expect(panel?.className).toContain("z-popover");
      expect(panel?.className).not.toContain("z-[80]");
    });
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => {
      expect(document.querySelector('[data-material-row-menu="panel"]')).toBeNull();
    });
  });

  it("AddMaterialsDialog detects duplicate content when uploading a file", async () => {
    mocks.checkReadingDuplicates.mockResolvedValue([
      {
        query: { filename: "survey.pdf", content_id: "hash_abc123" },
        kind: "same_content",
        material: {
          content_id: "hash_abc123",
          material_id: "dup_mat_1",
          filename: "survey.pdf",
          title: "Existing Survey",
          status: "ready",
          collections: [],
        },
        collections: [],
      },
    ]);
    const onDone = vi.fn();
    render(<AddMaterialsDialog mode="upload" onClose={vi.fn()} onDone={onDone} />);

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(["%PDF-1.4 sample"], "survey.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await screen.findByText(/Existing Survey/i);
    const submitBtn = screen.getByRole("button", { name: /^Upload$/i });
    fireEvent.click(submitBtn);
    expect(mocks.uploadMaterial).not.toHaveBeenCalled();
    await waitFor(() => expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ material_id: "dup_mat_1" })));
  });

  it("SymPyIsomorphicVariantPanel treats STEM MCQs as choice cards with keyboard navigation and non-parameter copy", async () => {
    mocks.requestIsomorphicVariant
      .mockResolvedValueOnce({
        entry_id: 9901,
        variant_id: "v_stem_mcq",
        status: "ready",
        isomorphic_variant: true,
        verification_badge: "blind_solver_saquet",
        verified_by: "blind_solver_saquet",
        assessment_modality: "stem_symbolic",
        question_mode: "choice",
        question: "已知 $g(x) = \\sin(3x)$，则 $g'(x)$ 等于（）",
        options: {
          A: "$\\cos(3x)$",
          B: "$3\\cos(3x)$",
          C: "$-3\\cos(3x)$",
          D: "$3\\sin(3x)$",
        },
        misconception_code: "chain_rule_missing_inner",
        misconception_tag: "复合函数求导漏乘内层导数",
        hint: "注意链式法则",
        bridge: "",
      })
      .mockResolvedValueOnce({
        entry_id: 9901,
        variant_id: "v_stem_mcq",
        status: "ready",
        isomorphic_variant: true,
        verification_badge: "blind_solver_saquet",
        verified_by: "blind_solver_saquet",
        assessment_modality: "stem_symbolic",
        question_mode: "choice",
        question: "已知 $g(x) = \\sin(3x)$，则 $g'(x)$ 等于（）",
        options: {
          A: "$\\cos(3x)$",
          B: "$3\\cos(3x)$",
          C: "$-3\\cos(3x)$",
          D: "$3\\sin(3x)$",
        },
        misconception_code: "chain_rule_missing_inner",
        misconception_tag: "复合函数求导漏乘内层导数",
        hint: "注意链式法则",
        bridge: "",
        explanation: "由链式法则得 $g'(x)=3\\cos(3x)$。",
        selected_option: "B",
        wrong_option_reason: "",
        graded: {
          correct: true,
          reason: "choice_exact",
          matched_trap: false,
          clears_misconception_alert: true,
        },
      });

    render(
      <SymPyIsomorphicVariantPanel
        entryId={9901}
        assessmentModality="stem_symbolic"
        language="zh"
      />,
    );
    fireEvent.click(screen.getByTestId("isomorphic-variant-trigger"));

    const optA = await screen.findByTestId("isomorphic-option-A");
    expect(screen.getByTestId("isomorphic-variant-reroll").textContent).toContain(
      "synergy.isomorphicNextVariant",
    );
    expect(screen.getByTestId("isomorphic-variant-reroll").textContent).not.toContain(
      "synergy.isomorphicReroll",
    );

    // ArrowDown moves selection from A -> B inside radiogroup
    fireEvent.click(optA);
    fireEvent.keyDown(optA, { key: "ArrowDown" });
    expect(screen.getByTestId("isomorphic-option-B").getAttribute("aria-checked")).toBe("true");

    fireEvent.click(screen.getByTestId("isomorphic-variant-submit"));
    const verdict = await screen.findByTestId("isomorphic-variant-verdict");
    expect(verdict.textContent).toContain("synergy.isomorphicChoicePassed");
    expect(verdict.textContent).not.toContain("synergy.isomorphicPassed");
  });

  it("WorkedExampleLadderCard suppresses MathRecallField and STEM fading jargon for non-STEM modalities", async () => {
    mocks.startEncodingLadder.mockResolvedValue({
      ladder_id: "ldr_verbal_1",
      kc_id: "kc_analogy",
      kc_label: "判断推理-类比推理",
      stage: "completion",
      completion_prompt: "先锁定词项的____关系，再核对方向。",
      completion_hint: "区分因果与种属。",
      self_explain_prompt: "为什么顺序相反的选项必须排除？",
      independent_prompt: "独立辨析同构类比题。",
      independent_hint: "用两步法检验。",
      attempts_completion: 0,
      attempts_independent: 0,
      degraded_from_independent: false,
      completed: false,
    });

    render(
      <WorkedExampleLadderCard
        userPrompt="颅内疾病 对于 （） 相当于 （） 对于 岩石断裂"
        assistantAnswer="D项为因果对应关系"
        assessmentModality="verbal_reasoning"
        autoStart={true}
      />,
    );

    const completionInput = await screen.findByTestId("ladder-completion-input");
    expect(completionInput.tagName).toBe("INPUT");
    expect(completionInput.getAttribute("placeholder")).toBe(
      "closedLoop.ladderReasoningCompletionPlaceholder",
    );
    expect(screen.queryByTestId("mock-math-recall-field")).toBeNull();
    expect(screen.getByTestId("ladder-submit-completion-btn").textContent).toContain(
      "closedLoop.ladderReasoningSubmitStep1",
    );
  });

  it("ChoiceAnswer uses backend-authoritative question.assessment_modality before submission", () => {
    const ambiguousEntry = {
      id: 7701,
      question: "请选出最恰当的一项：",
      question_type: "single_choice",
      options: { A: "选项一", B: "选项二", C: "选项三", D: "选项四" },
    } as never;
    const baseProps = {
      answer: "",
      busy: false,
      changeAnswer: vi.fn(),
      checkModality: null,
      choices: [
        ["A", "选项一"],
        ["B", "选项二"],
      ] as Array<[string, string]>,
      choicesHidden: true,
      choicesUnlocked: false,
      correct: null,
      draft: { controller: null, status: "idle" } as never,
      entry: ambiguousEntry,
      examMode: false,
      id: 7701,
      multi: false,
      recallDraft: "",
      recallDraftResult: null,
      recallFirstMode: true,
      reveal: vi.fn(),
      revealed: false,
      setChoicesUnlocked: vi.fn(),
      setRecallDraft: vi.fn(),
      setRecallDraftResult: vi.fn(),
      setRecallFirstMode: vi.fn(),
      t: ((k: string) => k) as never,
      workspaceId: "",
    };

    const { rerender } = render(
      <ChoiceAnswer
        {...baseProps}
        question={{
          entry: ambiguousEntry,
          state: { version: 1, review_count: 0, is_mistake: true, due_at: null },
          assessment_modality: "exam_mcq",
        }}
      />,
    );
    expect(screen.getByTestId("recall-first-cloak").getAttribute("data-modality")).toBe("exam_mcq");
    expect(screen.getByTestId("recall-first-input").tagName).toBe("TEXTAREA");
    expect(screen.queryByTestId("mock-math-recall-field")).toBeNull();

    rerender(
      <ChoiceAnswer
        {...baseProps}
        question={{
          entry: ambiguousEntry,
          state: { version: 1, review_count: 0, is_mistake: true, due_at: null },
          assessment_modality: "stem_symbolic",
        }}
      />,
    );
    expect(screen.getByTestId("recall-first-cloak").getAttribute("data-modality")).toBe(
      "stem_symbolic",
    );
    expect(screen.getByTestId("mock-math-recall-field")).toBeInTheDocument();
  });

  it("ReviewRatings renders locale-aware source punctuation without hardcoded Chinese colon in English mode", () => {
    const baseProps = {
      answer: "A",
      busy: false,
      conflict: false,
      correct: false,
      pending: { current: false },
      question: null,
      rate: vi.fn(),
      reference: {
        correct_answer: "D",
        explanation:
          "D项正确。\n\n来源 GongkaoNaoku · 2026年国家公务员录用考试《行测》题 · qid 19526255",
      },
      rubricGrade: null,
      showReference: vi.fn(),
      submission: { current: null },
      transferVerdict: null,
    };

    const enT = ((key: string, opts?: { source?: string }) => {
      if (key === "Source: {{source}}") return `Source: ${opts?.source ?? ""}`;
      return key;
    }) as never;

    const { rerender } = render(<ReviewRatings {...baseProps} t={enT} />);
    const enFooter = screen.getByTestId("practice-clean-source-footer");
    expect(enFooter.textContent).toBe("Source: 2026年国家公务员录用考试《行测》题");
    expect(enFooter.textContent).not.toContain("：");
    expect(enFooter.textContent).not.toContain("GongkaoNaoku");
    expect(enFooter.textContent).not.toContain("19526255");

    const zhT = ((key: string, opts?: { source?: string }) => {
      if (key === "Source: {{source}}") return `来源：${opts?.source ?? ""}`;
      return key;
    }) as never;
    rerender(<ReviewRatings {...baseProps} t={zhT} />);
    expect(screen.getByTestId("practice-clean-source-footer").textContent).toBe(
      "来源：2026年国家公务员录用考试《行测》题",
    );
  });

  it("ChoiceAnswer recall-first textarea ignores Ctrl+Enter during CJK IME composition", () => {
    const setChoicesUnlocked = vi.fn();
    render(
      <ChoiceAnswer
        answer=""
        busy={false}
        changeAnswer={vi.fn()}
        checkModality={null}
        choices={[
          ["A", "选项一"],
          ["B", "选项二"],
        ]}
        choicesHidden={true}
        choicesUnlocked={false}
        correct={null}
        draft={{ controller: null, status: "idle" } as never}
        entry={{
          id: 7702,
          question: "颅内疾病 对于 （ ） 相当于 （ ） 对于 岩石断裂",
          question_type: "single_choice",
          options: { A: "选项一", B: "选项二" },
          created_at: 1,
          updated_at: 1,
        }}
        examMode={false}
        id={7702}
        multi={false}
        question={{
          entry: {
            id: 7702,
            question: "颅内疾病 对于 （ ） 相当于 （ ） 对于 岩石断裂",
            question_type: "single_choice",
            options: { A: "选项一", B: "选项二" },
            created_at: 1,
            updated_at: 1,
          },
          state: { version: 1, review_count: 0, is_mistake: true, due_at: null },
          assessment_modality: "verbal_reasoning",
        }}
        recallDraft="因果"
        recallDraftResult={null}
        recallFirstMode={true}
        reveal={vi.fn()}
        revealed={false}
        setChoicesUnlocked={setChoicesUnlocked}
        setRecallDraft={vi.fn()}
        setRecallDraftResult={vi.fn()}
        setRecallFirstMode={vi.fn()}
        t={((k: string) => k) as never}
        workspaceId=""
      />,
    );

    const textarea = screen.getByTestId("recall-first-input");
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true, isComposing: true, keyCode: 229 });
    expect(setChoicesUnlocked).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true, isComposing: false, keyCode: 13 });
    expect(setChoicesUnlocked).toHaveBeenCalledWith(true);
  });
});
