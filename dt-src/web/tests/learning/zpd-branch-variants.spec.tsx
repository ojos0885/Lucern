import React from "react";
import {
  cleanup,
  createEvent,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import {
  StepBranchDrawer,
  extractDerivationAnchors,
  hasDerivationBranchableContent,
  type StepBranchBtwResponse,
  type StepBranchRequestPayload,
} from "@/components/learning/StepBranchDrawer";
import {
  ExamVariantPreviewCard,
  type ExamVariantPreviewItem,
} from "@/components/learning/ExamVariantPreviewCard";
import { TurnPostActionBar } from "@/features/chat/messages/TurnPostActionBar";
import {
  WhiteboardInlineQaSection,
  type InlineInterruptQaItem,
} from "@/features/whiteboard/components/WhiteboardInlineQaCard";

const FORBIDDEN_INTERNAL_CODES_RE =
  /\b(?:L0|L1|L2|KST|BKT|FSRS|ZPD|u_calc|j_chem|j_math|assisted_pass|independent_pass|change_point|opening_move|common_trap)\b/;

const RAW_MATH_DOLLAR_RE = /\$\$[^$]+\$\$|\$[^$\n]{1,120}\$/;

const copyMock = vi.hoisted(() => vi.fn(async (_text: string) => undefined));

vi.mock("@/lib/clipboard", () => ({
  copyText: (text: string) => copyMock(text),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => (
    <div data-testid="mock-md">{content}</div>
  ),
}));

const SAMPLE_DERIVATION_MD = [
  "求解 $\\int x e^x\\,dx$ 的分步推导：",
  "1. 先令 $u = x$，$dv = e^x\\,dx$，得到 $du = dx$ 与 $v = e^x$。",
  "2. 代入分部积分公式：$\\int u\\,dv = uv - \\int v\\,du = x e^x - \\int e^x\\,dx$。",
  "3. 整理积分结果并补常数项：$x e^x - e^x + C = (x-1)e^x + C$。",
].join("\n");

const SAMPLE_VARIANTS_ZH: ExamVariantPreviewItem[] = [
  {
    variant_id: "var_limit_param_1",
    variant_index: 1,
    title: "已知极限反求参数",
    change_point: "给定有限极限值，反推分子分母中的参数 $a, b$。",
    opening_move: "先由分母趋于 $0$ 得分子必趋于 $0$，再用泰勒展开对齐主部。",
    common_trap: "在加减项内部直接套等价无穷小替换导致主部抵消失真。",
    difficulty: "standard",
    question_type: "parameter_range",
    difficulty_label: "高频考法",
    question_type_label: "含参临界",
    preview_prompt: "已知 $\\lim_{x\\to 0}\\frac{e^{ax}-1-bx}{x^2}=2$，求 $a, b$。",
  },
  {
    variant_id: "var_limit_side_2",
    variant_index: 2,
    title: "分段函数左右极限辨析",
    change_point: "引入 $|x|$ 或 $e^{1/x}$ 考查单侧极限是否存在且相等。",
    opening_move: "将 $x\\to 0^+$ 与 $x\\to 0^-$ 拆开分别化简后比较两侧值。",
    common_trap: "直接去绝对值符号或忽略单侧无穷方向差异。",
    difficulty: "foundation",
    question_type: "proof_boundary",
    difficulty_label: "基础变式",
    question_type_label: "边界辨析",
  },
  {
    variant_id: "var_limit_pow_3",
    variant_index: 3,
    title: "$1^\\infty$ 幂指型综合转化",
    change_point: "把分式包装成 $[1+u(x)]^{v(x)}$ 幂指不定型。",
    opening_move: "先写成 $\\exp\\{\\lim v(x)\\ln[1+u(x)]\\}$ 再提主部。",
    common_trap: "单独把底数取极限成 $1$ 而误判结果等于 $1$。",
    difficulty: "challenge",
    question_type: "calculation",
    difficulty_label: "压轴拉分",
    question_type_label: "计算求解",
  },
];

describe("Route A · StepBranchDrawer, Turn/Whiteboard /branch Entry & ExamVariantPreviewCard", () => {
  beforeAll(async () => {
    await initI18n("zh");
  });

  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("extracts numbered steps & equations cleanly while ignoring plain prose", () => {
    const anchors = extractDerivationAnchors(SAMPLE_DERIVATION_MD, {
      language: "zh",
    });
    expect(anchors.length).toBeGreaterThanOrEqual(3);
    expect(anchors[0]?.stepIndex).toBe(1);
    expect(anchors[1]?.stepIndex).toBe(2);
    expect(anchors[2]?.stepIndex).toBe(3);
    expect(hasDerivationBranchableContent(SAMPLE_DERIVATION_MD)).toBe(true);

    const plainProse =
      "拉格朗日中值定理说明：只要函数在闭区间上连续、在开区间内可导，就一定能找到至少一个中间点，使该点处的瞬时变化率恰好等于区间两端的平均变化率。";
    expect(extractDerivationAnchors(plainProse)).toHaveLength(0);
    expect(hasDerivationBranchableContent(plainProse)).toBe(false);
  });

  it("StepBranchDrawer sends anchored step payload, handles spoiler & fallback, respects IME & Esc", async () => {
    const onClose = vi.fn();
    const onSubmitBranch = vi
      .fn<
        (
          payload: StepBranchRequestPayload,
          options?: { signal?: AbortSignal },
        ) => Promise<StepBranchBtwResponse>
      >()
      .mockResolvedValueOnce({
        answer: "第 2 步来自乘积求导逆过程：$(uv)' = u'v + uv'$。",
        spoiler_guarded: true,
        spoiler_notice: "当前步骤尚未通过，已触发防剧透保护。",
        status: "ok",
        copyable_prompt: "",
        latency_ms: 18,
      })
      .mockResolvedValueOnce({
        answer: "尚未配置模型，可复制防剧透提示词。",
        spoiler_guarded: false,
        spoiler_notice: "",
        status: "no_llm_configured",
        copyable_prompt: "Anchored Step 2 prompt",
        latency_ms: 5,
      });

    render(
      <StepBranchDrawer
        open
        onClose={onClose}
        sourceText={SAMPLE_DERIVATION_MD}
        parentSessionId="sess_main_1"
        stepScaffoldSessionId="scaf_l2_active"
        language="zh"
        onSubmitBranch={onSubmitBranch}
      />,
    );

    const drawer = screen.getByTestId("step-branch-drawer");
    expect(drawer.className).toContain("motion-reduce:transition-none");

    // Select Step 2 anchor explicitly
    fireEvent.click(screen.getByTestId("step-branch-anchor-2"));
    expect(screen.getByTestId("step-branch-active-anchor").textContent).toContain(
      "分部积分公式",
    );

    // IME composing Enter must NOT submit
    const input = screen.getByTestId("step-branch-input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "为什么有负号？" } });
    const composingEnter = createEvent.keyDown(input, {
      key: "Enter",
      code: "Enter",
      keyCode: 229,
      isComposing: true,
    });
    fireEvent(input, composingEnter);
    expect(composingEnter.defaultPrevented).toBe(true);
    expect(onSubmitBranch).not.toHaveBeenCalled();

    // Real submit sends anchored step_index=2 + derivation_anchor + anchor_excerpt
    fireEvent.click(screen.getByTestId("step-branch-submit-btn"));
    await waitFor(() => expect(onSubmitBranch).toHaveBeenCalledTimes(1));
    const firstPayload = onSubmitBranch.mock.calls[0]?.[0];
    expect(firstPayload).toMatchObject({
      question: "为什么有负号？",
      step_index: 2,
      parent_session_id: "sess_main_1",
      step_scaffold_session_id: "scaf_l2_active",
      language: "zh",
    });
    expect(firstPayload?.derivation_anchor).toBeTruthy();
    expect(firstPayload?.anchor_excerpt).toContain("分部积分");

    // Spoiler firewall banner rendered
    expect(await screen.findByTestId("step-branch-spoiler-banner")).toHaveTextContent(
      "防剧透保护",
    );

    // Second exchange triggers offline fallback with copyable prompt
    fireEvent.change(input, { target: { value: "还能怎么直观理解？" } });
    fireEvent.click(screen.getByTestId("step-branch-submit-btn"));
    const copyBtn = await screen.findByTestId("step-branch-copy-prompt");
    fireEvent.click(copyBtn);
    await waitFor(() =>
      expect(copyMock).toHaveBeenCalledWith("Anchored Step 2 prompt"),
    );

    // IME composing Escape must NOT close; plain Escape closes
    fireEvent.keyDown(window, { key: "Escape", isComposing: true });
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(window, { key: "Escape", isComposing: false });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("TurnPostActionBar mounts restrained /branch trigger on derivation replies without breaking refinement bar density or polluting main chat", async () => {
    const onPedagogyAction = vi.fn();
    const onSendFollowup = vi.fn();
    const onSubmitStepBranch = vi.fn().mockResolvedValue({
      answer: "把 $u=x$ 选为多项式是因为求导后降阶为 $1$。",
      spoiler_guarded: false,
      spoiler_notice: "",
      status: "ok",
      copyable_prompt: "",
      latency_ms: 12,
    });

    render(
      <TurnPostActionBar
        userPrompt="请用分部积分求 x e^x 的不定积分"
        assistantAnswer={`${SAMPLE_DERIVATION_MD}\n\n关键在于优先选求导后会迅速降阶的因子作为 $u$，确保剩余积分比原积分更简单。`}
        sessionId="sess_chat_42"
        isLastAssistant
        turnPedagogyMeta={{ stage: "direct", effective_band: "undergrad_exam", pace_delta: 0 }}
        onPedagogyAction={onPedagogyAction}
        onSendFollowup={onSendFollowup}
        onSubmitStepBranch={onSubmitStepBranch}
      />,
    );

    // Refinement bar MUST still hold exactly 4 buttons
    const refinementBar = screen.getByTestId("explanation-refinement-bar");
    expect(refinementBar.querySelectorAll("button")).toHaveLength(4);

    // Restrained step-branch trigger appears in its own sibling group
    const trigger = screen.getByTestId("step-branch-trigger");
    expect(refinementBar.contains(trigger)).toBe(false);
    fireEvent.click(trigger);

    const drawer = await screen.findByTestId("step-branch-drawer");
    expect(drawer).toBeInTheDocument();

    // Ask via quick starter inside drawer -> zero main-chat callback calls
    fireEvent.click(screen.getByTestId("step-branch-quick-0"));
    await waitFor(() => expect(onSubmitStepBranch).toHaveBeenCalledTimes(1));
    expect(onPedagogyAction).not.toHaveBeenCalled();
    expect(onSendFollowup).not.toHaveBeenCalled();

    // Esc closes drawer cleanly
    fireEvent.keyDown(window, { key: "Escape", isComposing: false });
    await waitFor(() =>
      expect(screen.queryByTestId("step-branch-drawer")).toBeNull(),
    );
  });

  it("WhiteboardInlineQaSection mounts restrained step-branch trigger per expanded card and submits anchored frame payload", async () => {
    const onSubmitQuestion = vi.fn();
    const onSubmitBranchQuestion = vi.fn().mockResolvedValue({
      answer: "这里的法向支持力在临界分离瞬间恰好降为零。",
      spoiler_guarded: false,
      spoiler_notice: "",
      status: "ok",
      copyable_prompt: "",
      latency_ms: 14,
    });
    const qaItems: InlineInterruptQaItem[] = [
      {
        id: "qa-1",
        frameId: "frame_2",
        question: "为什么第 2 帧这里令 $N=0$？",
        answer: "1. 临界分离瞬间接触面不再挤压。\n2. 此时支持力 $N=0$，仅剩重力提供向心力。",
        collapsed: false,
        anchorId: "wb-block-2",
        anchorNumber: 2,
      },
    ];

    render(
      <WhiteboardInlineQaSection
        frameIndex={1}
        composerOpen={false}
        asking={false}
        items={qaItems}
        narrationPlaying={false}
        wasPausedByInterrupt={false}
        onSubmitQuestion={onSubmitQuestion}
        onToggleCollapse={vi.fn()}
        onRemoveCard={vi.fn()}
        onCloseComposer={vi.fn()}
        onPauseNarration={vi.fn()}
        onResumeNarration={vi.fn()}
        onJumpToAnchor={vi.fn()}
        onSubmitBranchQuestion={onSubmitBranchQuestion}
      />,
    );

    fireEvent.click(screen.getByTestId("wb-step-branch-trigger"));
    expect(await screen.findByTestId("step-branch-drawer")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("step-branch-quick-0"));
    await waitFor(() => expect(onSubmitBranchQuestion).toHaveBeenCalledTimes(1));
    expect(onSubmitBranchQuestion.mock.calls[0]?.[0]).toMatchObject({
      frame_id: "frame_2",
      step_index: 2,
      language: "zh",
    });
    // Zero pollution of main whiteboard inline QA callback
    expect(onSubmitQuestion).not.toHaveBeenCalled();
  });

  it("ExamVariantPreviewCard renders 3 variants with KaTeX, switches tabs via click & keyboard, collapses cleanly, and leaks zero internal codes", () => {
    const onSelectVariant = vi.fn();
    const onTryVariant = vi.fn();

    const { rerender, container } = render(
      <ExamVariantPreviewCard
        topic="极限与洛必达法则"
        variants={[...SAMPLE_VARIANTS_ZH, SAMPLE_VARIANTS_ZH[0]]}
        language="zh"
        onSelectVariant={onSelectVariant}
        onTryVariant={onTryVariant}
      />,
    );

    const card = screen.getByTestId("exam-variant-preview-card");
    expect(card).toBeInTheDocument();
    // Deduplicates repeated variant_id defensively to strictly 3 tabs
    expect(card.querySelectorAll('[role="tab"]')).toHaveLength(3);

    // Highlighted 3 columns present with rendered KaTeX & zero raw $
    const changeBox = screen.getByTestId("exam-variant-change-point");
    const openingBox = screen.getByTestId("exam-variant-opening-move");
    const trapBox = screen.getByTestId("exam-variant-common-trap");
    expect(changeBox.querySelector(".katex")).toBeTruthy();
    expect(card.querySelectorAll(".katex-error")).toHaveLength(0);
    expect(changeBox.textContent).not.toMatch(RAW_MATH_DOLLAR_RE);
    expect(openingBox.textContent).toContain("泰勒展开");
    expect(trapBox.textContent).toContain("等价无穷小");
    expect(screen.getByTestId("exam-variant-difficulty-badge")).toHaveTextContent(
      "高频考法",
    );
    expect(screen.getByTestId("exam-variant-type-badge")).toHaveTextContent(
      "含参临界",
    );

    // Zero internal codes anywhere in visible text
    expect(card.textContent ?? "").not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);

    // Switch to Variant 3 via click
    const tab3 = screen.getByTestId("exam-variant-tab-3");
    fireEvent.click(tab3);
    expect(onSelectVariant).toHaveBeenCalledWith(SAMPLE_VARIANTS_ZH[2]);
    expect(screen.getByTestId("exam-variant-difficulty-badge")).toHaveTextContent(
      "压轴拉分",
    );

    // Keyboard ArrowLeft moves back to Variant 2
    fireEvent.keyDown(tab3, { key: "ArrowLeft" });
    expect(onSelectVariant).toHaveBeenLastCalledWith(SAMPLE_VARIANTS_ZH[1]);
    expect(screen.getByTestId("exam-variant-opening-move").textContent).toContain(
      "拆开分别化简",
    );

    // Try CTA triggers callback with active variant
    fireEvent.click(screen.getByTestId("exam-variant-try-btn"));
    expect(onTryVariant).toHaveBeenCalledWith(SAMPLE_VARIANTS_ZH[1]);

    // Collapse & re-expand
    const toggle = screen.getByTestId("exam-variant-collapse-toggle");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("exam-variant-panel")).toBeNull();
    fireEvent.click(toggle);
    expect(screen.getByTestId("exam-variant-panel")).toBeInTheDocument();

    // English bilingual check
    rerender(
      <ExamVariantPreviewCard
        topic="Limits"
        variants={SAMPLE_VARIANTS_ZH.map((v) => ({
          ...v,
          difficulty_label: undefined,
          question_type_label: undefined,
        }))}
        language="en"
      />,
    );
    expect(screen.getByTestId("exam-variant-preview-card").textContent).toContain(
      "Examiner Twists",
    );
    expect(screen.queryByTestId("exam-variant-try-btn")).toBeNull();

    // Empty variants renders null cleanly
    rerender(<ExamVariantPreviewCard topic="Empty" variants={[]} language="en" />);
    expect(container.firstChild).toBeNull();
  });

  it("extractDerivationAnchors rejects decimals/currency, keeps long display math, and prevents dangling step labels", () => {
    // Decimal lines and currency prose must NOT be treated as derivation steps or equations
    const decimalAndCurrency = [
      "3.14 is approximately pi.",
      "0.5 mol of salt costs $5, and two packs = $10 total.",
    ].join("\n");
    expect(extractDerivationAnchors(decimalAndCurrency, { language: "en" })).toHaveLength(0);
    expect(hasDerivationBranchableContent(decimalAndCurrency)).toBe(false);

    // Long multiline display math (> 320 chars) & \[...\] are preserved, not dropped by safeMathSlice
    const longAligned = [
      "$$",
      "\\begin{aligned}",
      "I &= \\int_0^{\\pi} \\sin^2(x)\\cos^2(x)\\,dx % keep comment stripped",
      "\\\\ &= \\frac{1}{4}\\int_0^{\\pi} \\sin^2(2x)\\,dx",
      "\\\\ &= \\frac{1}{8}\\int_0^{\\pi} (1 - \\cos 4x)\\,dx",
      "\\\\ &= \\frac{1}{8}\\left[x - \\frac{\\sin 4x}{4}\\right]_0^{\\pi} + \\frac{0}{1} + \\frac{0}{2} + \\frac{0}{3} + \\frac{0}{4} + \\frac{0}{5}",
      "\\\\ &= \\frac{\\pi}{8}",
      "\\end{aligned}",
      "$$",
    ].join("\n");
    expect(longAligned.length).toBeGreaterThan(340);
    const mathAnchors = extractDerivationAnchors(longAligned, { language: "en" });
    expect(mathAnchors).toHaveLength(1);
    expect(mathAnchors[0]?.excerpt).toContain("\\begin{aligned}");
    expect(mathAnchors[0]?.excerpt).not.toContain("keep comment stripped");

    // Step starting with a >70-char math span must not render a dangling " · "
    const longStepStart =
      "1. $\\int_0^\\pi \\sin^2(x)\\cos^2(x) + \\cos^4(x) + \\sin^4(x)\\,dx = \\frac{5\\pi}{8}$ 由恒等变形得到";
    const stepAnchors = extractDerivationAnchors(longStepStart, { language: "zh" });
    expect(stepAnchors).toHaveLength(1);
    expect(stepAnchors[0]?.label).not.toMatch(/·\s*$/);

    // Two separate numbered lists get unique stepIndex values
    const twoLists = "1. 第一法先求导\n2. 第一法找驻点\n1. 第二法配方法\n2. 第二法看顶点";
    const listAnchors = extractDerivationAnchors(twoLists, { language: "zh" });
    expect(listAnchors).toHaveLength(4);
    expect(new Set(listAnchors.map((a) => a.stepIndex)).size).toBe(4);
  });

  it("StepBranchDrawer portals to document.body, survives open/clear aborts without loading deadlock, omits locator=0, and carries local follow-up context", async () => {
    let rejectPending: ((err: unknown) => void) | null = null;
    const onSubmitBranch = vi
      .fn<
        (
          payload: StepBranchRequestPayload,
          options?: { signal?: AbortSignal },
        ) => Promise<StepBranchBtwResponse>
      >()
      .mockImplementationOnce(
        (_payload, options) =>
          new Promise<StepBranchBtwResponse>((_resolve, reject) => {
            rejectPending = reject;
            options?.signal?.addEventListener("abort", () => {
              reject(new DOMException("Aborted", "AbortError"));
            });
          }),
      )
      .mockResolvedValueOnce({
        answer: "因为 $d(\\cos x) = -\\sin x\\,dx$。",
        spoiler_guarded: false,
        spoiler_notice: "",
        status: "ok",
        copyable_prompt: "",
        latency_ms: 10,
      })
      .mockResolvedValueOnce({
        answer: "换元时同步把上下限代入 $u=\\cos x$ 即可。",
        spoiler_guarded: false,
        spoiler_notice: "",
        status: "ok",
        copyable_prompt: "",
        latency_ms: 11,
      });

    const host = document.createElement("div");
    document.body.appendChild(host);
    const { rerender, unmount } = render(
      <StepBranchDrawer
        open
        onClose={vi.fn()}
        sourceText={SAMPLE_DERIVATION_MD}
        locator={0}
        language="zh"
        onSubmitBranch={onSubmitBranch}
      />,
      { container: host },
    );

    // Portal renders directly under document.body (outside transformed host container)
    const drawer = screen.getByTestId("step-branch-drawer");
    expect(host.contains(drawer)).toBe(false);
    expect(drawer.parentElement).toBe(document.body);

    // Start an in-flight request, then close and reopen drawer: must NOT deadlock loading=true
    fireEvent.click(screen.getByTestId("step-branch-quick-0"));
    await waitFor(() => expect(onSubmitBranch).toHaveBeenCalledTimes(1));
    expect(onSubmitBranch.mock.calls[0]?.[0].locator).toBeUndefined();

    rerender(
      <StepBranchDrawer
        open={false}
        onClose={vi.fn()}
        sourceText={SAMPLE_DERIVATION_MD}
        locator={0}
        language="zh"
        onSubmitBranch={onSubmitBranch}
      />,
    );
    expect(rejectPending).toBeTruthy();

    rerender(
      <StepBranchDrawer
        open
        onClose={vi.fn()}
        sourceText={SAMPLE_DERIVATION_MD}
        locator={0}
        language="zh"
        onSubmitBranch={onSubmitBranch}
      />,
    );

    // Quick starter is enabled again (no deadlock!) and pending spinner was pruned
    const quickBtn = screen.getByTestId("step-branch-quick-0");
    expect(quickBtn).not.toBeDisabled();
    fireEvent.click(quickBtn);
    expect(await screen.findByTestId("step-branch-answer")).toHaveTextContent("cos x");

    // Second turn inside the same branch carries prior local Q&A read-only in context_excerpt
    const input = screen.getByTestId("step-branch-input");
    fireEvent.change(input, { target: { value: "那上下限怎么变？" } });
    fireEvent.click(screen.getByTestId("step-branch-submit-btn"));
    await waitFor(() => expect(onSubmitBranch).toHaveBeenCalledTimes(3));
    expect(onSubmitBranch.mock.calls[2]?.[0].context_excerpt).toContain("[Branch Q]");
    expect(onSubmitBranch.mock.calls[2]?.[0].context_excerpt).toContain("cos x");

    // Clicking "Clear branch" during a 4th in-flight request aborts it and immediately re-enables quick starters
    onSubmitBranch.mockImplementationOnce(
      (_payload, options) =>
        new Promise<StepBranchBtwResponse>((_resolve, reject) => {
          options?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        }),
    );
    fireEvent.change(input, { target: { value: "第四轮挂起测试" } });
    fireEvent.click(screen.getByTestId("step-branch-submit-btn"));
    await waitFor(() => expect(onSubmitBranch).toHaveBeenCalledTimes(4));
    fireEvent.click(screen.getByTestId("step-branch-clear-btn"));
    expect(screen.queryAllByTestId("step-branch-exchange")).toHaveLength(0);
    expect(screen.getByTestId("step-branch-quick-0")).not.toBeDisabled();

    unmount();
    host.remove();
  });

  it("TurnPostActionBar hides /branch on decimal/currency prose and resets open drawer when turnId changes", async () => {
    const { rerender } = render(
      <TurnPostActionBar
        turnId="turn-currency"
        userPrompt="How much does salt cost?"
        assistantAnswer={"3.14 is roughly pi.\n0.5 mol costs $5, and two packs = $10 total in everyday shopping."}
        isLastAssistant
        onSendFollowup={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("step-branch-trigger")).toBeNull();

    rerender(
      <TurnPostActionBar
        turnId="turn-deriv-1"
        userPrompt="Derive"
        assistantAnswer={SAMPLE_DERIVATION_MD}
        isLastAssistant
        locator={0}
        onSendFollowup={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByTestId("step-branch-trigger"));
    expect(await screen.findByTestId("step-branch-drawer")).toBeInTheDocument();

    // Switching turnId closes the previous turn's drawer cleanly
    rerender(
      <TurnPostActionBar
        turnId="turn-deriv-2"
        userPrompt="Derive next"
        assistantAnswer={SAMPLE_DERIVATION_MD}
        isLastAssistant
        locator={0}
        onSendFollowup={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("step-branch-drawer")).toBeNull();
  });

  it("WhiteboardInlineQaSection closes drawer when card is removed and avoids duplicate anchor testids; ExamVariantPreviewCard moves keyboard focus across all 3 tabs and handles NaN defaultActiveIndex", async () => {
    const qaItems: InlineInterruptQaItem[] = [
      {
        id: "qa-1",
        frameId: "frame_2",
        question: "为什么这里令 $N=0$？",
        answer: `1. 临界分离瞬间接触面不再挤压。\n2. 此时支持力 $N=0$。\n${"补充说明".repeat(120)}`,
        collapsed: false,
        anchorId: "wb-block-2",
        anchorNumber: 2,
      },
    ];
    const { rerender } = render(
      <WhiteboardInlineQaSection
        frameIndex={1}
        composerOpen={false}
        asking={false}
        items={qaItems}
        narrationPlaying={false}
        wasPausedByInterrupt={false}
        onSubmitQuestion={vi.fn()}
        onToggleCollapse={vi.fn()}
        onRemoveCard={vi.fn()}
        onCloseComposer={vi.fn()}
        onPauseNarration={vi.fn()}
        onResumeNarration={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("wb-step-branch-trigger"));
    expect(await screen.findByTestId("step-branch-drawer")).toBeInTheDocument();
    // Single unique step-branch-anchor-2 testid even when initialAnchor and step 2 share index 2
    expect(screen.getAllByTestId("step-branch-anchor-2")).toHaveLength(1);
    // Long answer excerpt is clipped cleanly
    expect(screen.getByTestId("step-branch-active-anchor").textContent!.length).toBeLessThan(360);

    // Removing the card closes the drawer automatically
    rerender(
      <WhiteboardInlineQaSection
        frameIndex={1}
        composerOpen={false}
        asking={false}
        items={[]}
        narrationPlaying={false}
        wasPausedByInterrupt={false}
        onSubmitQuestion={vi.fn()}
        onToggleCollapse={vi.fn()}
        onRemoveCard={vi.fn()}
        onCloseComposer={vi.fn()}
        onPauseNarration={vi.fn()}
        onResumeNarration={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("step-branch-drawer")).toBeNull();

    // ExamVariantPreviewCard: survives NaN defaultActiveIndex & moves DOM focus across Tab 1 -> 2 -> 3
    const onSelect = vi.fn();
    render(
      <ExamVariantPreviewCard
        topic="极限"
        defaultActiveIndex={Number.NaN}
        variants={[
          ...SAMPLE_VARIANTS_ZH,
          { ...SAMPLE_VARIANTS_ZH[0], variant_id: "different_id_same_title" },
        ]}
        language="zh"
        onSelectVariant={onSelect}
      />,
    );
    const tab1 = screen.getByTestId("exam-variant-tab-1");
    const tab2 = screen.getByTestId("exam-variant-tab-2");
    const tab3 = screen.getByTestId("exam-variant-tab-3");
    expect(screen.getAllByRole("tab")).toHaveLength(3);

    tab1.focus();
    fireEvent.keyDown(document.activeElement!, { key: "ArrowRight" });
    expect(document.activeElement).toBe(tab2);
    expect(tab2).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(document.activeElement!, { key: "ArrowRight" });
    expect(document.activeElement).toBe(tab3);
    expect(tab3).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(document.activeElement!, { key: "Home" });
    expect(document.activeElement).toBe(tab1);
    expect(tab1).toHaveAttribute("aria-selected", "true");
  });
});
