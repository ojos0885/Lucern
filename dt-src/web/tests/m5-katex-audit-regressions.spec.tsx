import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { renderMathJaxFallbackSvg } from "@/lib/mathjax-fallback";
import { ensureMathDelimited, normalizeMathMarkup } from "@/lib/latex-normalize";
import { processMarkdownContent } from "@/lib/latex";
import { healStreamingTailMarkdown } from "@/lib/stream-markdown-healer";
import { stabilizeStreamingMarkdown } from "@/lib/markdown-display";
import { splitParagraphFold } from "@/features/pedagogy/model/paragraph-fold";
import { parseNoteMarkdown } from "@/lib/note-markdown";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { StopLineVerifyDialog } from "@/features/pedagogy/components/StopLineVerifyDialog";
import { AdaptivePlacementDialog } from "@/features/pedagogy/components/AdaptivePlacementDialog";
import { QuickIntakeCard } from "@/features/pedagogy/components/QuickIntakeCard";
import { StemAtlasCatalogPanel } from "@/features/pedagogy/components/StemAtlasCatalogPanel";
import { TextbookKcBridgeChip } from "@/components/reading/TextbookKcBridgeChip";
import { CockpitSmartNextAction } from "@/components/learning/CockpitSmartNextAction";
import { MasteryHandoffCards } from "@/components/chat/home/MasteryHandoffCard";
import NotebookConsole from "@/components/notebook/NotebookConsole";
import { DiagnosisRadarChart } from "@/features/review/components/DiagnosisRadarChart";
import { ReviewSubjectDiagnosisPanel } from "@/features/review/components/ReviewSubjectDiagnosisPanel";

const b4aMocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  startStemPlacement: vi.fn(),
  answerStemPlacement: vi.fn(),
  commitStemPlacement: vi.fn(),
  fetchStemSubjectOutline: vi.fn(),
  submitLearnerIntake: vi.fn(),
  listTextbookKcLinks: vi.fn(),
  createTextbookKcLink: vi.fn(),
  deleteTextbookKcLink: vi.fn(),
  fetchClassroomOutcomes: vi.fn(),
  getSubjectDiagnosis: vi.fn(),
  getPracticeHistory: vi.fn(),
  launchPrereqDetour: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: b4aMocks.routerPush, replace: b4aMocks.routerReplace }),
  usePathname: () => "/learning/practice",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/features/pedagogy/transport/stem-atlas-api", async (original) => {
  const actual = await original<typeof import("@/features/pedagogy/transport/stem-atlas-api")>();
  return {
    ...actual,
    startStemPlacement: b4aMocks.startStemPlacement,
    answerStemPlacement: b4aMocks.answerStemPlacement,
    commitStemPlacement: b4aMocks.commitStemPlacement,
    fetchStemSubjectOutline: b4aMocks.fetchStemSubjectOutline,
  };
});

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (original) => {
  const actual = await original<typeof import("@/features/pedagogy/transport/guidance-policy-api")>();
  return {
    ...actual,
    submitLearnerIntake: b4aMocks.submitLearnerIntake,
  };
});

vi.mock("@/lib/learning-api", async (original) => {
  const actual = await original<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    listTextbookKcLinks: b4aMocks.listTextbookKcLinks,
    createTextbookKcLink: b4aMocks.createTextbookKcLink,
    deleteTextbookKcLink: b4aMocks.deleteTextbookKcLink,
  };
});

vi.mock("@/features/pedagogy/transport/knowledge-map-api", async (original) => {
  const actual = await original<typeof import("@/features/pedagogy/transport/knowledge-map-api")>();
  return {
    ...actual,
    fetchClassroomOutcomes: b4aMocks.fetchClassroomOutcomes,
  };
});

vi.mock("@/components/notebook/useNotebookLibrary", () => ({
  useNotebookLibrary: () => ({
    notebooks: [],
    selectedId: null,
    selected: null,
    loading: false,
    detailLoading: false,
    error: null,
    detailError: null,
    select: vi.fn(),
    reload: vi.fn(async () => undefined),
    create: vi.fn(async () => null),
    rename: vi.fn(async () => undefined),
    remove: vi.fn(async () => undefined),
    editRecord: vi.fn(async () => undefined),
    removeRecord: vi.fn(async () => undefined),
    relocateRecord: vi.fn(async () => undefined),
  }),
}));

vi.mock("@/features/review/transport/review-workbench-api", async (original) => {
  const actual = await original<typeof import("@/features/review/transport/review-workbench-api")>();
  return {
    ...actual,
    getSubjectDiagnosis: b4aMocks.getSubjectDiagnosis,
    getPracticeHistory: b4aMocks.getPracticeHistory,
    launchPrereqDetour: b4aMocks.launchPrereqDetour,
  };
});

function visibleTextWithoutMathML(root: Element): string {
  const clone = root.cloneNode(true) as Element;
  clone.querySelectorAll(".katex-mathml").forEach((el) => el.remove());
  return clone.textContent ?? "";
}

function assertCleanKatexDom(root: Element, minKatexCount = 1): void {
  expect(root.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(minKatexCount);
  expect(root.querySelectorAll(".katex-error").length).toBe(0);
  const visible = visibleTextWithoutMathML(root);
  expect(visible).not.toContain("$");
  expect(visible).not.toContain("\\text");
  expect(visible).not.toContain("\\circ");
  expect(visible).not.toContain("\\chi");
}

describe("M5 Full-Stack KaTeX Audit Regressions (Unmocked)", () => {
  it("P0-1: Layer 4 MathJax rescue blocks \\href{javascript:...} / \\style XSS and isolates \\gdef macros", () => {
    const xssHref = renderMathJaxFallbackSvg(r_raw("\\href{javascript:alert(1)}{click}"), false);
    if (xssHref) {
      expect(xssHref).not.toMatch(/<a\b/i);
      expect(xssHref).not.toMatch(/javascript:/i);
    }
    const xssStyle = renderMathJaxFallbackSvg(r_raw("\\style{background:url(x)}{a}"), false);
    if (xssStyle) {
      expect(xssStyle).not.toMatch(/url\(/i);
    }

    // Macro isolation: defining \gdef\secret{42} in one render must NOT leak to a later render
    renderMathJaxFallbackSvg(r_raw("\\gdef\\dtsecret{42}\\dtsecret"), false);
    const leaked = renderMathJaxFallbackSvg(r_raw("\\dtsecret"), false);
    expect(leaked).toBeNull();
  });

  it("P0-2: Currency ranges stay literal prose in normalizeMathMarkup and Notes markdown importer", () => {
    const cases = [
      "Costs $50 to $100 per seat.",
      "Compare $50 or $100 tiers.",
      "Range is $50-$100 today.",
      "Prices: $100, $200, and $300.",
      "价格是$50到$100之间。",
    ];
    for (const sample of cases) {
      const normalized = normalizeMathMarkup(sample);
      // Escaped first `$` (`\$50` / `\$100`) prevents remark-math from forming a math span.
      expect(normalized).toMatch(/\\\$(?:50|100)/);
      const rendered = render(<InlineMathText text={sample} />);
      expect(rendered.container.querySelectorAll(".katex").length).toBe(0);
      expect(rendered.container.textContent).toContain("$");
      rendered.unmount();

      const blocks = parseNoteMarkdown(sample, (txt) => [
        {
          id: "p1",
          type: "paragraph",
          props: {},
          content: [{ type: "text", text: txt, styles: {} }],
          children: [],
        },
      ]);
      const inlineTypes = blocks.flatMap((b) =>
        Array.isArray(b.content) ? b.content.map((c: { type?: string }) => c.type) : [],
      );
      expect(inlineTypes).not.toContain("inlineMath");
    }

    // Legitimate inline math still renders cleanly
    const mathBlocks = parseNoteMarkdown("Formula $E = mc^2$ works.", (txt) => [
      {
        id: "p2",
        type: "paragraph",
        props: {},
        content: [{ type: "text", text: txt, styles: {} }],
        children: [],
      },
    ]);
    const mathTypes = mathBlocks.flatMap((b) =>
      Array.isArray(b.content) ? b.content.map((c: { type?: string }) => c.type) : [],
    );
    expect(mathTypes).toContain("inlineMath");
  });

  it("P1-4 / P1-5 / P1-7 / P1-8: Inline code spans, \\label equation refs, bare \\ce, and \\\\ linebreaks stay intact", () => {
    const { container } = render(
      <InlineMathText text={"Run `echo $a and $b` then solve $x^2 = 4$."} />,
    );
    expect(container.querySelectorAll(".katex").length).toBe(1);
    expect(container.textContent).toContain("`echo $a and $b`");

    const processed = processMarkdownContent(
      "Code `echo $$PID` and $$E = mc^2 \\label{eq:e}$$ see \\eqref{eq:e}",
    );
    expect(processed).toContain("`echo $$PID`");
    expect(processed).toContain("\\tag{1}");

    expect(normalizeMathMarkup("Water is \\ce{H2O} at \\pu{9.8 m/s^2}.")).toContain("$\\ce{H2O}$");
    expect(normalizeMathMarkup("$$a = 1\\\\\\alpha = 2$$")).toContain("\\\\\\alpha");

    expect(ensureMathDelimited("\\(\\alpha_t\\)")).toBe("\\(\\alpha_t\\)");
    expect(ensureMathDelimited("\\[E=mc^2\\]")).toBe("\\[E=mc^2\\]");
    expect(ensureMathDelimited("\\theta_t")).toBe("$\\theta_t$");
  });

  it("P1-10 / P1-11: Streaming healer & One-Bite paragraph fold preserve partial/display math cleanly", () => {
    expect(healStreamingTailMarkdown("Check \\(x^2 + 1")).toBe("Check \\(x^2 + 1\\)");
    expect(healStreamingTailMarkdown("Typing $x^")).toBe("Typing $x^");
    expect(healStreamingTailMarkdown("Typing $\\left(x")).toBe("Typing $\\left(x");
    expect(stabilizeStreamingMarkdown("Use `$$` for display math")).toBe(
      "Use `$$` for display math",
    );

    const longDoc = [
      "Intro paragraph ".repeat(14),
      "\\[\na = 1\n\nb = 2\n\\]",
      "Follow-up paragraph ".repeat(14),
      "Closing paragraph ".repeat(14),
    ].join("\n\n");
    const folded = splitParagraphFold(longDoc, 220);
    expect(folded.shouldFold).toBe(true);
    // Neither preview nor remainder may contain an unmatched \[ or \]
    const countOpen = (s: string) => (s.match(/\\\[/g) ?? []).length;
    const countClose = (s: string) => (s.match(/\\\]/g) ?? []).length;
    expect(countOpen(folded.preview)).toBe(countClose(folded.preview));
    expect(countOpen(folded.remainder)).toBe(countClose(folded.remainder));
  });

  it("P0-4: Real unmocked KaTeX renders in StopLineVerifyDialog", async () => {
    // StopLineVerifyDialog renders KaTeX in prompt & anti-rabbit-hole note
    const stopRender = render(
      <StopLineVerifyDialog
        open
        bookId="b1"
        moduleId="m1"
        moduleName="Calculus"
        stopLine={{
          summary: "Verify $\\int_0^1 x^2 dx = \\frac{1}{3}$",
          verification_prompt: "Prove $\\frac{d}{dx}(x^3) = 3x^2$",
          anti_rabbit_hole_note: "Skip measure-theoretic $\\sigma$-algebras for now.",
          verification_mode: "open_check",
          status: "in_progress",
          verified_at: null,
          criteria: [],
        }}
        onClose={vi.fn()}
        onVerified={vi.fn()}
      />,
    );
    expect(document.body.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(document.body.querySelector(".katex-error")).toBeNull();
    stopRender.unmount();
  });

  it("Track 2.5F CSS regression: block formula .katex-display stays transparent (no first-symbol tint box) and table right-edge gradient anchors at 100% 0", () => {
    const css = readFileSync(
      path.resolve(process.cwd(), "app/learning-typography.css"),
      "utf8",
    );
    const mathDisplayRule = css.match(
      /\.md-renderer\[data-md-variant\]\s+\.dt-math-display\s*>\s*\.katex-display\s*\{([^}]*)\}/,
    );
    expect(mathDisplayRule).not.toBeNull();
    const mathBody = mathDisplayRule![1];
    expect(mathBody).toMatch(/background:\s*transparent\s*;/);
    expect(mathBody).not.toMatch(/linear-gradient|radial-gradient|background-attachment/);

    const tableRule = css.match(
      /\.md-renderer\[data-md-variant\]\s+\.dt-markdown-table\s*\{([^}]*)\}/,
    );
    expect(tableRule).not.toBeNull();
    expect(tableRule![1]).toMatch(
      /linear-gradient\(to left,\s*var\(--dt-table-bg\)\s+30%,\s*transparent\)\s+100%\s+0/,
    );
  });
});

function r_raw(s: string): string {
  return s;
}

describe("B4a Full-Site KaTeX Audit Regressions (Unmocked)", () => {
  beforeAll(() => {
    initI18n("zh");
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("renders real KaTeX (0 bare $, 0 \\text/\\circ/\\chi, 0 .katex-error) across AdaptivePlacementDialog summary & skip note", async () => {
    b4aMocks.startStemPlacement.mockResolvedValueOnce({
      session_token: "tok-1",
      question_index: 1,
      max_questions: 10,
      completed: false,
      current_item: {
        kc_id: "j_phys.u03.t01.s1",
        kc_name: "冰水混合物温度 $0^\\circ\\text{C}$",
        module_name: "热学基础 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$",
        question_type: "choice",
        prompt: "计算 $(-a)^n$ 与 $\\chi^2$ 的符号规律",
        options: { A: "$0^\\circ\\text{C}$", B: "$(-a)^n$" },
      },
    });
    b4aMocks.answerStemPlacement.mockResolvedValueOnce({
      completed: false,
      question_index: 2,
      max_questions: 10,
      last_feedback: {
        skipped: true,
        note: "跳过提示：先巩固 $0^\\circ\\text{C}$ 与 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$ 换算。",
      },
      next_item: {
        kc_id: "j_math.u01.t02.s1",
        kc_name: "乘方 $(-a)^n$",
        module_name: "有理数",
        question_type: "short",
        prompt: "求 $(-a)^n$ 在 $n=2$ 时的符号",
      },
    });
    b4aMocks.commitStemPlacement.mockResolvedValueOnce({
      path_id: "path_1",
      exempted_count: 2,
      zero_base_fast_start: false,
      starting_kp_name: "卡方检验 $\\chi^2$ 与 $(-a)^n$ 综合",
      message: "已定位到 $0^\\circ\\text{C}$ 起点",
      m0_prereqs: [
        {
          atlas_kc_id: "j_phys.u03.t01.s1",
          name_zh: "摄氏度 $0^\\circ\\text{C}$ 与质量 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$",
          subject_id: "j_phys",
        },
      ],
    });

    render(
      <AdaptivePlacementDialog
        open
        pathId="path_1"
        subjectId="j_phys"
        onClose={vi.fn()}
        onApplied={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("stem-placement-start-btn"));
    await screen.findByTestId("stem-placement-skip-item-btn");
    fireEvent.click(screen.getByTestId("stem-placement-skip-item-btn"));

    await waitFor(() => {
      expect(document.body.textContent).toContain("跳过提示");
    });
    assertCleanKatexDom(document.body, 3);
  });

  it("renders AdaptivePlacementDialog summary m0_prereqs & starting_kp_name via KaTeX", async () => {
    b4aMocks.startStemPlacement.mockResolvedValueOnce({
      session_token: "tok-sum",
      question_index: 1,
      max_questions: 10,
      completed: true,
      current_item: null,
      summary: {
        path_id: "path_2",
        exempted_count: 1,
        zero_base_fast_start: false,
        starting_kp_name: "热力学 $0^\\circ\\text{C}$ 与 $\\chi^2$ 分布",
        message: "准备就绪 $(-a)^n$",
        m0_prereqs: [
          {
            atlas_kc_id: "j_math.u01.k1",
            name_zh: "质量单位 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$ 与 $(-a)^n$",
            subject_id: "j_math",
          },
        ],
      },
    });

    render(
      <AdaptivePlacementDialog
        open
        pathId="path_2"
        subjectId="j_math"
        onClose={vi.fn()}
        onApplied={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("stem-placement-start-btn"));
    await screen.findByTestId("stem-placement-summary");
    assertCleanKatexDom(screen.getByTestId("stem-placement-summary"), 3);
  });

  it("renders real KaTeX in QuickIntakeCard, StemAtlasCatalogPanel, TextbookKcBridgeChip, CockpitSmartNextAction, MasteryHandoffCards & NotebookConsole", async () => {
    // 1. QuickIntakeCard
    b4aMocks.submitLearnerIntake.mockResolvedValueOnce({
      recommended_first_kp_title: "首课：$(-a)^n$ 与 $\\chi^2$ 对比",
      recommended_entry_href: "/learning/mastery/p1",
      next_kst_placement_available: false,
    });
    const intake = render(
      <QuickIntakeCard
        pathId="p1"
        knowledgePoints={[
          { id: "k1", name: "冰点 $0^\\circ\\text{C}$ 标定" },
          { id: "k2", name: "单位 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$" },
        ]}
      />,
    );
    assertCleanKatexDom(intake.container, 2);
    fireEvent.click(screen.getByTestId("intake-submit-btn"));
    await screen.findByTestId("intake-result-banner");
    assertCleanKatexDom(intake.container, 4);
    intake.unmount();

    // 2. StemAtlasCatalogPanel
    b4aMocks.fetchStemSubjectOutline.mockResolvedValueOnce({
      subject_id: "j_phys",
      units: [
        {
          unit_id: "u03",
          name_zh: "物态变化 $0^\\circ\\text{C}$ 与质量 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$",
          recommended_hours: 4,
          topics: [{ topic_id: "t1", name_zh: "温度", sub_kcs: [] }],
        },
      ],
    });
    const catalog = render(<StemAtlasCatalogPanel />);
    fireEvent.click(screen.getByTestId("stem-subject-outline-toggle-j_phys"));
    await waitFor(() => {
      expect(screen.getByTestId("stem-subject-outline-preview-j_phys").querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    });
    assertCleanKatexDom(screen.getByTestId("stem-subject-outline-preview-j_phys"), 2);
    catalog.unmount();

    // 3. TextbookKcBridgeChip (<option> stripped + saved list KaTeX)
    b4aMocks.fetchStemSubjectOutline.mockResolvedValueOnce({
      subject_id: "j_chem",
      units: [
        {
          unit_id: "u01",
          name_zh: "温度 $0^\\circ\\text{C}$ 单元",
          recommended_hours: 2,
          topics: [
            {
              topic_id: "t1",
              name_zh: "质量",
              sub_kcs: [
                {
                  sub_kc_id: "kc1",
                  name_zh: "单位 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$ 与 $\\chi^2$",
                },
              ],
            },
          ],
        },
      ],
    });
    b4aMocks.listTextbookKcLinks.mockResolvedValueOnce([
      {
        link_id: "lnk1",
        material_id: "mat1",
        subject_id: "j_chem",
        unit_id: "u01",
        atlas_kc_id: "kc1",
        kc_name_zh: "幂运算 $(-a)^n$ 与 $0^\\circ\\text{C}$",
        locator_from: 12,
        locator_to: 12,
        label: "p.12",
      },
    ]);
    const bridge = render(<TextbookKcBridgeChip materialId="mat1" currentLocator={12} />);
    fireEvent.click(screen.getByTestId("textbook-kc-bridge-trigger"));
    const popover = await screen.findByTestId("textbook-kc-bridge-popover");
    await waitFor(() => {
      expect(screen.getByTestId("bridge-link-item-lnk1").querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    });
    assertCleanKatexDom(screen.getByTestId("bridge-link-item-lnk1"), 2);
    const unitOptions = Array.from(screen.getByTestId("bridge-unit-select").querySelectorAll("option")).map((o) => o.textContent ?? "");
    const kcOptions = Array.from(screen.getByTestId("bridge-kc-select").querySelectorAll("option")).map((o) => o.textContent ?? "");
    for (const optText of [...unitOptions, ...kcOptions]) {
      expect(optText).not.toContain("$");
      expect(optText).not.toContain("\\text");
      expect(optText).not.toContain("\\circ");
      expect(optText).not.toContain("\\chi");
    }
    expect(popover).toBeInTheDocument();
    bridge.unmount();

    // 4. CockpitSmartNextAction
    const cockpit = render(
      <CockpitSmartNextAction
        attentionCount={1}
        dueMistakesCount={0}
        estimatedMinutes={5}
        resumeCard={{
          title: "复盘 $0^\\circ\\text{C}$ 与 $(-a)^n$",
          href: "/learning/reading/r1",
          subtitle: "含 $\\chi^2$ 检验要点",
        }}
      />,
    );
    assertCleanKatexDom(cockpit.container, 3);
    cockpit.unmount();

    // 5. MasteryHandoffCards
    const handoff = render(
      <MasteryHandoffCards
        handoffs={[
          {
            kind: "open",
            path_id: "p1",
            path_name: "初中数学",
            session_id: "s1",
            session_title: "Lesson 1",
            session_running: false,
            session_awaiting: false,
            session_messages: 3,
            session_updated_at: 1700000000,
            module_id: "m1",
            module_name: "统计 $\\chi^2$ 与 $(-a)^n$",
            emoji: "",
            reason: "先巩固 $0^\\circ\\text{C}$ 与 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$",
            opening_message: "继续学习",
            mastered: 1,
            objectives: 5,
            due_reviews: 0,
          },
        ]}
      />,
    );
    assertCleanKatexDom(handoff.container, 4);
    handoff.unmount();

    // 6. NotebookConsole (classroom highlights title + readable KC label, no raw kp_id slug)
    b4aMocks.fetchClassroomOutcomes.mockResolvedValueOnce([
      {
        id: "out-1",
        kind: "note",
        title: "关键结论：$0^\\circ\\text{C}$ 与 $(-a)^n$",
        prompt: "总结",
        body: "",
        revision: 1,
        updated_at: 1700000000,
        metadata: {
          kp_id: "j_math.u11.t01.s1",
          kc_label: "$\\chi^2$ 检验与 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$",
        },
      },
      {
        id: "out-2",
        kind: "note",
        title: "裸 ID 屏蔽验证",
        prompt: "总结",
        body: "",
        revision: 1,
        updated_at: 1700000000,
        metadata: {
          kp_id: "j_phys.u04.t01.s1",
        },
      },
    ]);
    const notebook = render(<NotebookConsole initialSection="highlights" />);
    const card1 = await screen.findByTestId("notebooks-highlight-card-out-1");
    assertCleanKatexDom(card1, 4);
    expect(card1.textContent).not.toContain("j_math.u11.t01.s1");
    const card2 = await screen.findByTestId("notebooks-highlight-card-out-2");
    expect(card2.textContent).not.toContain("j_phys.u04.t01.s1");
    notebook.unmount();
  });

  it("renders real KaTeX in DiagnosisRadarChart and ReviewSubjectDiagnosisPanel with 0 bare $ or raw TeX", async () => {
    const modules = [
      {
        module_id: "m1",
        name: "温度 $0^\\circ\\text{C}$ 测量",
        order: 1,
        total_kcs: 4,
        covered_kcs: 2,
        avg_mastery_pct: 40,
        covered_avg_mastery_pct: 80,
        due_count: 1,
        unresolved_mistakes: 0,
        evidence_counts: { independent: 2, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
        kcs: [
          {
            kc_id: "k1",
            name: "质量 $\\text{t}, \\text{kg}, \\text{g}, \\text{mg}$",
            module_id: "m1",
            bkt_p_known: 0.82,
            retrievability: 0.9,
            epistemic_tier: "mastered_fresh" as const,
            card_count: 1,
            due_count: 0,
            unresolved_mistakes: 0,
            verified_attempts: 2,
            roi_score: 0.5,
            fire_implicit_credited: false,
            fire_last_credited_at: null,
            fire_consecutive_implicit: 0,
          },
        ],
      },
      {
        module_id: "m2",
        name: "统计 $\\chi^2$ 分析",
        order: 2,
        total_kcs: 3,
        covered_kcs: 1,
        avg_mastery_pct: 25,
        covered_avg_mastery_pct: 75,
        due_count: 1,
        unresolved_mistakes: 0,
        evidence_counts: { independent: 1, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
        kcs: [],
      },
      {
        module_id: "m3",
        name: "幂运算 $(-a)^n$",
        order: 3,
        total_kcs: 3,
        covered_kcs: 1,
        avg_mastery_pct: 30,
        covered_avg_mastery_pct: 90,
        due_count: 0,
        unresolved_mistakes: 0,
        evidence_counts: { independent: 1, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
        kcs: [],
      },
    ];

    // DiagnosisRadarChart (SVG 3+ modules + HTML activeModule header)
    const radar = render(
      <DiagnosisRadarChart
        modules={modules}
        selectedModuleId="m1"
        onSelectModule={vi.fn()}
      />,
    );
    assertCleanKatexDom(radar.container, 1);
    radar.unmount();

    // ReviewSubjectDiagnosisPanel
    b4aMocks.getSubjectDiagnosis.mockResolvedValueOnce({
      subject_id: "j_math",
      subject_name: "初中数学",
      grade_band: "junior_high",
      days: 30,
      kpis: {
        covered_kcs: 4,
        total_kcs: 10,
        avg_mastery_pct: 32,
        covered_avg_mastery_pct: 80,
        avg_r_pct: 85,
        independent_accuracy_pct: 80,
        independent_graded: 4,
        window_independent_graded: 4,
        due_count: 2,
        unresolved_mistakes: 0,
        leech_count: 0,
      },
      modules,
      daily_trend: [],
      top_misconceptions: [],
      prereq_root_causes: [],
    });
    b4aMocks.getPracticeHistory.mockResolvedValueOnce({
      items: [],
      total: 0,
      has_more: false,
    });

    const diag = render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );
    await waitFor(() => {
      expect(diag.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(3);
    });
    assertCleanKatexDom(diag.container, 3);
    diag.unmount();
  });
});
