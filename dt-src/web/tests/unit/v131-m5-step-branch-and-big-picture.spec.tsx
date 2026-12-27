import React, { createRef } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";
import {
  extractDerivationAnchors,
  hasDerivationBranchableContent,
} from "@/components/learning/StepBranchDrawer";
import { TurnNavigator } from "@/components/chat/home/TurnNavigator";
import { TurnPostActionBar } from "@/features/chat/messages/TurnPostActionBar";
import {
  splitStepwiseBlocks,
  stripInternalSurfaceLeakage,
} from "@/features/pedagogy/model/paragraph-fold";
import {
  buildBigPictureOutline,
  buildChatOutline,
  type ChatOutlineEntry,
} from "@/lib/chat-outline";

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => (
    <div data-testid="mock-md">{content}</div>
  ),
}));

const HISTORICAL_DERIVATION = [
  "求解 $\\int x e^x\\,dx$ 的完整分步推导：",
  "1. 令 $u = x$，$dv = e^x\\,dx$，于是 $du = dx$ 且 $v = e^x$。",
  "2. 套用分部积分公式：$\\int u\\,dv = uv - \\int v\\,du = x e^x - \\int e^x\\,dx$。",
  "3. 计算剩余积分并补积分常数：$x e^x - e^x + C = (x - 1)e^x + C$。",
].join("\n");

const CONCEPTUAL_HEADINGS = [
  "### 核心直觉",
  "连续性保证函数图像在区间内部不断裂，不会出现突然跳跃导致割线斜率落空的断点。",
  "",
  "### 必要边界条件",
  "闭区间连续与开区间可导缺一不可，例如在尖点处左右导数不等就会让中值点消失。",
  "",
  "### 考场常见误区",
  "直接套结论却不先核验端点连续性，或在分母可能为零的区间盲目应用柯西形式。",
].join("\n");

const CONCEPTUAL_MULTI_PARAGRAPH = [
  "化学平衡本质上是动态平衡，正反应速率与逆反应速率在宏观上恰好相等，因此各组分浓度不再随时间发生净变化，但微观粒子的碰撞与转化从未停止。",
  "",
  "当外界条件如温度、压强或反应物浓度发生改变时，原有平衡会被打破，系统将沿着能够减弱这种外界改变的方向移动，直到在新的条件下重新建立起动态平衡。",
  "",
  "需要特别注意催化剂只同等程度地降低正逆反应的活化能，因此它能显著缩短达到平衡所需的时间，却不会改变平衡常数或最终的平衡转化率。",
].join("\n");

class MockResizeObserver {
  callback: ResizeObserverCallback;
  constructor(cb: ResizeObserverCallback) {
    this.callback = cb;
  }
  observe() {}
  unobserve() {}
  disconnect() {}
}

describe("v1.3.1 M5 · Historical StepBranchDrawer, Conceptual Anchors, Stepwise Disclosure & Big Picture Outline", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    const i18n = initI18n("zh");
    await ensureLanguage("zh");
    await i18n.changeLanguage("zh");
    if (typeof window.ResizeObserver === "undefined") {
      (window as unknown as { ResizeObserver: unknown }).ResizeObserver =
        MockResizeObserver;
    }
  });

  afterEach(() => {
    cleanup();
  });

  it("extracts anchors for multi-heading and multi-paragraph conceptual answers while rejecting short plain prose", () => {
    const headingAnchors = extractDerivationAnchors(CONCEPTUAL_HEADINGS, {
      language: "zh",
    });
    expect(headingAnchors.length).toBe(3);
    expect(headingAnchors[0]?.label).toContain("要点 1");
    expect(headingAnchors[0]?.label).toContain("核心直觉");
    expect(hasDerivationBranchableContent(CONCEPTUAL_HEADINGS)).toBe(true);

    const paraAnchors = extractDerivationAnchors(CONCEPTUAL_MULTI_PARAGRAPH, {
      language: "zh",
    });
    expect(paraAnchors.length).toBe(3);
    expect(paraAnchors[0]?.label).toContain("段落 1");
    expect(hasDerivationBranchableContent(CONCEPTUAL_MULTI_PARAGRAPH)).toBe(true);

    const shortProse =
      "拉格朗日中值定理说明：闭区间连续且开区间可导时，存在中间点使切线斜率等于割线斜率。";
    expect(extractDerivationAnchors(shortProse)).toHaveLength(0);
    expect(hasDerivationBranchableContent(shortProse)).toBe(false);
  });

  it("unlocks StepBranchDrawer on historical assistant turns (derivations & conceptual paragraphs) without showing refinement/pace noise", async () => {
    const onPedagogyAction = vi.fn();
    const onSubmitStepBranch = vi.fn().mockResolvedValue({
      answer: "这是因为催化剂同等降低正逆反应活化能，不改变平衡常数。",
      spoiler_guarded: false,
      spoiler_notice: "",
      status: "ok",
      copyable_prompt: "",
      latency_ms: 15,
    });

    const { rerender } = render(
      <TurnPostActionBar
        userPrompt="讲一下化学平衡和催化剂的作用"
        assistantAnswer={CONCEPTUAL_MULTI_PARAGRAPH}
        sessionId="sess_hist_1"
        turnId="turn_old_1"
        isLastAssistant={false}
        turnPedagogyMeta={{ stage: "direct", effective_band: "undergrad_exam", pace_delta: 0 }}
        onPedagogyAction={onPedagogyAction}
        onSubmitStepBranch={onSubmitStepBranch}
      />,
    );

    // Historical turn stays quiet: no refinement chips, no pace controls, no analogy bar.
    expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();
    expect(screen.queryByTestId("guided-followup-bar")).toBeNull();
    expect(screen.queryByTestId("analogy-feedback-strip")).toBeNull();

    // Historical StepBranch trigger IS unlocked and marked historical.
    const entryBar = screen.getByTestId("step-branch-entry-bar");
    expect(entryBar).toHaveAttribute("data-historical", "true");
    const trigger = screen.getByTestId("step-branch-trigger");
    expect(trigger).toHaveTextContent("回溯追问");

    fireEvent.click(trigger);
    const drawer = await screen.findByTestId("step-branch-drawer");
    expect(drawer).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("step-branch-quick-0"));
    await waitFor(() => expect(onSubmitStepBranch).toHaveBeenCalledTimes(1));
    expect(onPedagogyAction).not.toHaveBeenCalled();

    // Switching turnId resets drawer state cleanly.
    rerender(
      <TurnPostActionBar
        userPrompt="下一问"
        assistantAnswer={HISTORICAL_DERIVATION}
        sessionId="sess_hist_1"
        turnId="turn_old_2"
        isLastAssistant={false}
        onPedagogyAction={onPedagogyAction}
        onSubmitStepBranch={onSubmitStepBranch}
      />,
    );
    expect(screen.queryByTestId("step-branch-drawer")).toBeNull();
  });

  it("shows local steps for short guided math even when follow-up suggestions are suppressed", () => {
    const onSendFollowup = vi.fn();
    const { rerender } = render(
      <TurnPostActionBar
        userPrompt="陪我拆题，先别给答案。"
        assistantAnswer="先看 $x=0$ 时分子分母的值。别把 $0/0$ 当成零。第一次求导应该保留哪个系数？"
        turnId="short-exercise"
        isLastAssistant
        turnPedagogyMeta={{ stage: "coach", suppress_followup_suggestions: true }}
        onSendFollowup={onSendFollowup}
      />,
    );
    fireEvent.click(screen.getByTestId("stepwise-disclosure-trigger"));
    expect(screen.getByTestId("stepwise-step-1")).toHaveTextContent("$x=0$");
    expect(screen.queryByTestId("stepwise-step-2")).toBeNull();
    fireEvent.click(screen.getByTestId("stepwise-next-btn"));
    expect(screen.getByTestId("stepwise-step-2")).toHaveTextContent("$0/0$");
    expect(screen.queryByTestId("step-branch-trigger")).toBeNull();
    expect(onSendFollowup).not.toHaveBeenCalled();
    rerender(
      <TurnPostActionBar
        userPrompt="只给一句提示"
        assistantAnswer="只比较 $x$ 的次数。"
        isLastAssistant
        turnId="single"
        turnPedagogyMeta={{ stage: "coach", suppress_followup_suggestions: true }}
      />,
    );
    expect(screen.queryByTestId("stepwise-disclosure-trigger")).toBeNull();
  });

  it("keeps inline math, decimal values and code intact when splitting a guided start", () => {
    const result = splitStepwiseBlocks("Check $f(1.2)$ first. Avoid dividing by zero. Which term vanishes?", { guided: true });
    expect(result.steps.map(step => step.body)).toEqual([
      "Check $f(1.2)$ first.", "Avoid dividing by zero.", "Which term vanishes?",
    ]);
    expect(splitStepwiseBlocks("先比较 $a。b$。再试一次。", { guided: true }).steps[0].body).toContain("$a。b$");
    expect(splitStepwiseBlocks("~~~\nitem. text. point.\n~~~", { guided: true }).steps).toHaveLength(1);
  });

  it("splits multi-step derivations atomically, strips CoT/internal KC IDs, and links StepwiseDisclosureCard to StepBranchDrawer", async () => {
    const dirtyInput = [
      "<think>Internal reasoning chain that must never surface</think>",
      "参考知识点 h_math.u02.t02.s2 的分步推导：",
      "1. 令 $u = x$，$dv = e^x\\,dx$。",
      "2. 代入公式：\n$$\n\\int u\\,dv = uv - \\int v\\,du\n$$",
      "3. 合并整理得到最终原函数 $(x - 1)e^x + C$。",
    ].join("\n\n");

    const scrubbed = stripInternalSurfaceLeakage(dirtyInput);
    expect(scrubbed).not.toContain("Internal reasoning chain");
    expect(scrubbed).not.toContain("h_math.u02.t02.s2");

    const split = splitStepwiseBlocks(dirtyInput, { language: "zh" });
    expect(split.shouldDiscloseStepwise).toBe(true);
    expect(split.steps.length).toBeGreaterThanOrEqual(3);
    // Display math block stays intact inside a single step.
    const mathStep = split.steps.find((s) => s.body.includes("$$"));
    expect(mathStep?.body).toContain("\\int u\\,dv = uv - \\int v\\,du");

    const onSubmitStepBranch = vi.fn();
    render(
      <TurnPostActionBar
        userPrompt="求分部积分"
        assistantAnswer={HISTORICAL_DERIVATION}
        sessionId="sess_stepwise_1"
        turnId="turn_stepwise_1"
        isLastAssistant={false}
        onSubmitStepBranch={onSubmitStepBranch}
      />,
    );

    // Step-by-step disclosure starts closed (content-first zero noise).
    expect(screen.queryByTestId("stepwise-disclosure-card")).toBeNull();
    fireEvent.click(screen.getByTestId("stepwise-disclosure-trigger"));

    expect(screen.getByTestId("stepwise-disclosure-card")).toBeInTheDocument();
    // Reveals step 1 first inside native searchable <details open>.
    const step1 = screen.getByTestId("stepwise-step-1");
    expect(step1.tagName).toBe("DETAILS");
    expect(step1).toHaveAttribute("open");
    expect(screen.queryByTestId("stepwise-step-2")).toBeNull();

    // Reveal step 2 progressively.
    fireEvent.click(screen.getByTestId("stepwise-next-btn"));
    expect(screen.getByTestId("stepwise-step-2")).toBeInTheDocument();

    // Clicking "追问这一步" on step 2 opens StepBranchDrawer anchored to step 2.
    fireEvent.click(screen.getByTestId("stepwise-branch-step-2"));
    const drawer = await screen.findByTestId("step-branch-drawer");
    expect(drawer).toBeInTheDocument();
    expect(screen.getByTestId("step-branch-active-anchor").textContent).toContain(
      "分部积分",
    );
  });

  it("builds sanitized Big Picture outline and toggles it in TurnNavigator via click, Alt+O, and Esc", () => {
    const rawEntries = buildChatOutline(
      [
        {
          id: 1,
          role: "user",
          content: "帮我理清泰勒展开和拉格朗日余项 u_calc.u03.t04.s1",
          parentMessageId: null,
        },
        {
          id: 2,
          role: "assistant",
          content:
            "<think>plan response</think>\n### 泰勒展开核心思想\n1. 先取函数在一点的各阶导数。\n2. 用多项式逼近局部形态。\n3. 估计截断误差余项。",
          parentMessageId: 1,
        },
        {
          id: 3,
          role: "user",
          content: "拉格朗日余项的几何意义是什么？",
          parentMessageId: 2,
        },
        {
          id: 4,
          role: "assistant",
          content: "### 余项误差边界\n它是高阶中值定理的推广。",
          parentMessageId: 3,
        },
        {
          id: 5,
          role: "user",
          content: "给一道考研真题变形练手",
          parentMessageId: 4,
        },
        {
          id: 6,
          role: "assistant",
          content: "### 含参极限真题实战\n利用泰勒展开对齐主部。",
          parentMessageId: 5,
        },
      ],
      {},
    );

    expect(rawEntries).toHaveLength(3);
    expect(rawEntries[0]?.title).not.toContain("u_calc.u03.t04.s1");
    expect(rawEntries[0]?.reply).not.toContain("plan response");
    expect(rawEntries[0]?.topicHeading).toBe("泰勒展开核心思想");
    expect(rawEntries[0]?.stepCount).toBe(3);

    const bigPicture = buildBigPictureOutline(rawEntries, rawEntries[1]?.key ?? null);
    expect(bigPicture.goalTitle).toBe("泰勒展开核心思想");
    expect(bigPicture.activeOrdinal).toBe(2);
    expect(bigPicture.progressPercent).toBe(67);
    expect(bigPicture.milestones.map((m) => m.status)).toEqual([
      "completed",
      "current",
      "upcoming",
    ]);

    const scrollRef = createRef<HTMLDivElement>();
    const onJump = vi.fn();
    const onJumpToBottom = vi.fn();
    const entries: ChatOutlineEntry[] = rawEntries;

    render(
      <div style={{ position: "relative" }}>
        <div ref={scrollRef}>
          <div data-chat-column="true" />
        </div>
        <TurnNavigator
          entries={entries}
          scrollRootRef={scrollRef}
          onJump={onJump}
          onJumpToBottom={onJumpToBottom}
        />
      </div>,
    );

    // Closed by default; opens via Alt+O keyboard shortcut even when gutter measurement is narrow.
    expect(screen.queryByTestId("big-picture-panel")).toBeNull();
    fireEvent.keyDown(window, { key: "o", altKey: true });

    const panel = screen.getByTestId("big-picture-panel");
    expect(panel).toBeInTheDocument();
    expect(screen.getByTestId("big-picture-goal")).toHaveTextContent(
      "泰勒展开核心思想",
    );
    expect(screen.getByTestId("big-picture-milestone-1")).toHaveTextContent("3 步");

    // Clicking a milestone jumps directly to its turn anchor key.
    fireEvent.click(screen.getByTestId("big-picture-milestone-2"));
    expect(onJump).toHaveBeenCalledWith(entries[1]?.key);

    // Reopen via toggle button and close cleanly with Esc.
    fireEvent.click(screen.getByTestId("big-picture-toggle"));
    expect(screen.getByTestId("big-picture-panel")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("big-picture-jump-latest"));
    expect(onJumpToBottom).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("big-picture-toggle"));
    expect(screen.getByTestId("big-picture-panel")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("big-picture-panel")).toBeNull();
  });
});
