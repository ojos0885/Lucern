import React from "react";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";
import {
  CAPABILITY_VISIBILITY_MAP,
  isEntryVisibleInStudio,
  isSurfaceVisible,
  resolveEffectiveUiPreset,
} from "@/features/pedagogy/model/surface-visibility";
import { splitParagraphFold } from "@/features/pedagogy/model/paragraph-fold";
import {
  invalidateVoiceCapabilities,
  prewarmVoiceCapabilities,
} from "@/features/pedagogy/store/voice-capabilities-store";
import VoiceStructurePopover, {
  shouldOfferVoiceStructure,
} from "@/features/pedagogy/components/VoiceStructurePopover";
import { CognitiveBandOnboardingStrip } from "@/features/pedagogy/components/CognitiveBandOnboardingStrip";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { TurnPostActionBar } from "@/features/chat/messages/TurnPostActionBar";
import { RuntimeTurnGuardBanner } from "@/features/chat/messages/RuntimeTurnGuardBanner";
import { createChatTimers } from "@/features/chat/model/chat-timers";
import { useChatTransport } from "@/features/chat/adapter/useChatTransport";
import { hydrateSessionMessages } from "@/features/chat/adapter/hydration";
import { createSessionEntry, initialState } from "@/features/chat/adapter/reducer";
import { TraceCache } from "@/features/chat/trace/memory";
import type {
  AdapterRuntimeRefs,
  RunnerRecord,
} from "@/features/chat/adapter/types";
import type {
  LearningProfileResponse,
  StructureQuestionResponse,
  VoiceCapabilitiesResponse,
} from "@/features/pedagogy/model/types";
import type { TurnPedagogyMeta } from "@/contracts/generated/turn-protocol";

const apiMocks = vi.hoisted(() => ({
  fetchLearningProfile: vi.fn<() => Promise<LearningProfileResponse>>(),
  saveLearningProfile: vi.fn<
    (payload: Record<string, unknown>, workspaceId?: string) => Promise<LearningProfileResponse>
  >(),
  fetchVoiceCapabilities: vi.fn<() => Promise<VoiceCapabilitiesResponse>>(),
  structureVoiceQuestion: vi.fn<() => Promise<StructureQuestionResponse>>(),
  apiFetch: vi.fn(),
}));

vi.mock("@/features/pedagogy/transport/learning-profile-api", () => ({
  fetchLearningProfile: apiMocks.fetchLearningProfile,
  saveLearningProfile: apiMocks.saveLearningProfile,
}));

vi.mock("@/features/pedagogy/transport/voice-structurer-api", () => ({
  fetchVoiceCapabilities: apiMocks.fetchVoiceCapabilities,
  structureVoiceQuestion: apiMocks.structureVoiceQuestion,
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    apiFetch: apiMocks.apiFetch,
  };
});

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="mock-md">{content}</div>,
}));

function makeProfileResponse(
  overrides: Partial<LearningProfileResponse["effective"]> = {},
): LearningProfileResponse {
  const effective: LearningProfileResponse["effective"] = {
    initialized: true,
    cognitive_band: "undergrad_exam",
    sub_band: "default",
    ui_surface_preset: "exam_prep",
    show_all_pro_tools: false,
    focus_spoiler_lock: false,
    auto_adapt_mastery: true,
    learning_worldview: { preset: "none", custom_domain: "" },
    pedagogy_rhythm: { feynman_first: "gentle", one_bite: "auto" },
    has_workspace_override: false,
    source_scope: "account",
    ...overrides,
  };
  return {
    account: {
      initialized: effective.initialized,
      cognitive_band: overrides.cognitive_band ?? effective.cognitive_band,
      sub_band: effective.sub_band,
      ui_surface_preset: effective.ui_surface_preset,
      show_all_pro_tools: effective.show_all_pro_tools,
      focus_spoiler_lock: effective.focus_spoiler_lock,
      auto_adapt_mastery: effective.auto_adapt_mastery,
      learning_worldview: effective.learning_worldview,
      pedagogy_rhythm: effective.pedagogy_rhythm,
    },
    workspace: {},
    effective,
  };
}

class FakeSpeechRecognition {
  static instances: FakeSpeechRecognition[] = [];
  continuous = false;
  interimResults = false;
  lang = "zh-CN";
  onresult: ((ev: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0?: { transcript?: string } }> }) => void) | null = null;
  onerror: ((ev: { error?: string }) => void) | null = null;
  onend: (() => void) | null = null;
  startCalls = 0;
  stopCalls = 0;

  constructor() {
    FakeSpeechRecognition.instances.push(this);
  }

  start() {
    this.startCalls += 1;
  }

  stop() {
    this.stopCalls += 1;
  }
}

beforeEach(async () => {
  await ensureLanguage("zh");
  initI18n("zh");
  vi.clearAllMocks();
  invalidateVoiceCapabilities();
  FakeSpeechRecognition.instances = [];
  apiMocks.fetchLearningProfile.mockResolvedValue(
    makeProfileResponse({ initialized: false, cognitive_band: "undergrad_exam" }),
  );
  apiMocks.saveLearningProfile.mockImplementation(async (payload) =>
    makeProfileResponse({
      initialized: (payload.initialized as boolean | undefined) ?? true,
      cognitive_band:
        payload.cognitive_band === null
          ? "undergrad_exam"
          : ((payload.cognitive_band as LearningProfileResponse["effective"]["cognitive_band"]) ??
            "undergrad_exam"),
      sub_band:
        (payload.sub_band as LearningProfileResponse["effective"]["sub_band"]) ?? "default",
    }),
  );
  apiMocks.fetchVoiceCapabilities.mockResolvedValue({
    stt_configured: true,
    tts_configured: false,
    tts_free_fallback: false,
    stt_tier: "cloud",
  });
  apiMocks.structureVoiceQuestion.mockResolvedValue({
    known: "函数在闭区间连续",
    stuck_point: "不知道怎么构造辅助函数",
    goal: "证明存在零点",
    formatted_prompt: "我已知：函数在闭区间连续\n卡点：不知道怎么构造辅助函数\n目标：证明存在零点",
    used_llm: true,
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  delete (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition;
  delete (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition;
});

describe("M1 Surface Visibility Matrix", () => {
  it("enforces S5 §7.1 CAPABILITY_VISIBILITY_MAP across presets, normalization, and archived paper/co-writer locks", () => {
    expect(resolveEffectiveUiPreset({ cognitive_band: "foundational" })).toBe("focused_study");
    expect(resolveEffectiveUiPreset({ cognitive_band: "undergrad_exam" })).toBe("exam_prep");
    expect(resolveEffectiveUiPreset({ cognitive_band: "research_pro" })).toBe("exam_prep");
    expect(
      resolveEffectiveUiPreset({
        cognitive_band: "foundational",
        ui_surface_preset: "research_studio",
      }),
    ).toBe("exam_prep");

    expect(CAPABILITY_VISIBILITY_MAP.co_writer.focused_study).toBe("hidden");
    expect(CAPABILITY_VISIBILITY_MAP.co_writer.exam_prep).toBe("hidden");
    expect(CAPABILITY_VISIBILITY_MAP.co_writer.research_studio).toBe("hidden");

    // sidebar_due_badge is hidden on focused_study and visible on exam_prep (research_studio normalizes to exam_prep).
    expect(isSurfaceVisible("sidebar_due_badge", { uiSurfacePreset: "focused_study" })).toBe("hidden");
    expect(isSurfaceVisible("sidebar_due_badge", { uiSurfacePreset: "exam_prep" })).toBe("visible");
    expect(
      isSurfaceVisible("sidebar_due_badge", {
        uiSurfacePreset: "focused_study",
        includeSurfaceFolded: true,
      }),
    ).toBe("hidden");

    // Hard-locked archived surfaces remain hidden regardless of folded-surface flags or context predicates.
    for (const locked of ["co_writer", "paper_workbench", "bib_import", "paper_library"] as const) {
      expect(isSurfaceVisible(locked, { uiSurfacePreset: "focused_study" })).toBe("hidden");
      expect(isSurfaceVisible(locked, { uiSurfacePreset: "focused_study", includeSurfaceFolded: true })).toBe("hidden");
      expect(
        isSurfaceVisible(locked, {
          uiSurfacePreset: "focused_study",
          context: { materialKind: "paper", hasPapers: true },
        }),
      ).toBe("hidden");
    }

    // Active context predicates for non-archived surfaces still wake cleanly.
    expect(
      isSurfaceVisible("math_lab", {
        uiSurfacePreset: "exam_prep",
        context: { formulaSelected: true },
      }),
    ).toBe("visible");
    expect(
      isSurfaceVisible("turn_micro_check", {
        uiSurfacePreset: "exam_prep",
        context: { explicitCoach: true },
      }),
    ).toBe("visible");

    // /co-writer entries stay hidden in Studio regardless of flags.
    expect(isEntryVisibleInStudio("/co-writer")).toBe(false);
    expect(isEntryVisibleInStudio("/co-writer", { uiSurfacePreset: "focused_study" })).toBe(false);
    expect(
      isEntryVisibleInStudio("/co-writer", {
        uiSurfacePreset: "focused_study",
        includeSurfaceFolded: true,
      }),
    ).toBe(false);
  });
});

describe("M1 Paragraph Fold", () => {
  it("keeps $$...$$ display math and fenced code blocks atomic and splits only above 520 effective chars with >=3 blocks", () => {
    const mathOnlyLong = [
      "引言部分简短说明思路。",
      "$$\n" + "x_{n+1} = \\frac{1}{2}\\left(x_n + \\frac{a}{x_n}\\right) + ".repeat(20) + "0\n$$",
      "结论如下：收敛成立。",
    ].join("\n\n");
    expect(splitParagraphFold(mathOnlyLong).shouldFold).toBe(false);

    const twoBlocksLong = [
      "甲".repeat(300),
      "乙".repeat(300),
    ].join("\n\n");
    expect(splitParagraphFold(twoBlocksLong).shouldFold).toBe(false);

    const multiParaWithAtomicMathAndCode = [
      "第一段先梳理题目的核心结构，我们把复杂条件拆成局部单调性与边界估计两步来观察，从而避免一上来直接展开繁琐代数式导致迷失方向。".repeat(5),
      "$$\n\\int_0^1 x e^x \\, dx = \\left[x e^x\\right]_0^1 - \\int_0^1 e^x \\, dx\n$$",
      "```python\ndef step_check(x):\n\n    return x * 2\n```",
      "最后一段归纳常见易错点：切记先核对区间端点开闭与导数符号变化，再合并常数项得出最终数值，切忌跳步写出未经检验的中间结论。".repeat(5),
    ].join("\n\n");

    const result = splitParagraphFold(multiParaWithAtomicMathAndCode, 520);
    expect(result.shouldFold).toBe(true);
    expect(result.preview.length).toBeGreaterThan(0);
    expect(result.remainder.length).toBeGreaterThan(0);
    // Display math and fenced code blocks must stay whole inside either preview or remainder.
    const combined = `${result.preview}\n\n${result.remainder}`;
    expect(combined).toContain("$$\n\\int_0^1 x e^x");
    expect(combined).toContain("```python\ndef step_check(x):\n\n    return x * 2\n```");
    expect((result.preview.match(/\$\$/g) ?? []).length % 2).toBe(0);
    expect((result.remainder.match(/\$\$/g) ?? []).length % 2).toBe(0);
    expect((result.preview.match(/```/g) ?? []).length % 2).toBe(0);
    expect((result.remainder.match(/```/g) ?? []).length % 2).toBe(0);
  });

  it("keeps <details>...</details> blocks with internal blank lines atomic when starting before char 286", () => {
    const intro = "先明确解题方向：观察闭区间上的连续性与端点符号变化，再决定辅助函数形式。".repeat(6);
    expect(intro.length).toBeLessThan(286);

    const detailsBlock = [
      "<details><summary>展开分步推导</summary>",
      "",
      "第一步：设辅助函数并检查连续性条件。",
      "",
      "<details><summary>嵌套提示</summary>",
      "",
      "端点处若已有零点可直接结束证明。",
      "",
      "</details>",
      "",
      "第二步：利用介值定理完成证明。",
      "</details>",
    ].join("\n");

    const outro = "总结归纳：写出完整结论前务必再次核对端点开闭与区间条件，确保每一步推导都有依据且不遗漏边界情形。".repeat(6);
    const markdown = [intro, detailsBlock, outro].join("\n\n");

    const result = splitParagraphFold(markdown, 520);
    expect(result.shouldFold).toBe(true);
    expect(
      (result.preview.match(/<details\b/gi) ?? []).length,
    ).toBe((result.preview.match(/<\/details\s*>/gi) ?? []).length);
    expect(
      (result.remainder.match(/<details\b/gi) ?? []).length,
    ).toBe((result.remainder.match(/<\/details\s*>/gi) ?? []).length);
    expect(result.preview).toContain(detailsBlock);
  });

  it("tracks unescaped $$ parity across same-line close+reopen sequences in both preview and remainder", () => {
    const intro = "第一步梳理问题条件并给出初始换元与边界分析思路。".repeat(8);
    expect(intro.length).toBeLessThan(286);

    const mixedMathBlock = "$$x = 1$$ and $$\ny = 2\n\nz = 3\n$$";
    const middle = "接着检查导数符号并结合单调性判断唯一零点所在区间，同时排除驻点处的退化情形。".repeat(5);
    const outro = "最后汇总边界验证与数值结果，确认结论在全部允许参数范围内保持一致。".repeat(5);
    const markdown = [intro, mixedMathBlock, middle, outro].join("\n\n");

    const result = splitParagraphFold(markdown, 520);
    expect(result.shouldFold).toBe(true);
    expect((result.preview.match(/\$\$/g) ?? []).length % 2).toBe(0);
    expect((result.remainder.match(/\$\$/g) ?? []).length % 2).toBe(0);
    expect(
      result.preview.includes(mixedMathBlock) || result.remainder.includes(mixedMathBlock),
    ).toBe(true);
  });
});

describe("M1 Voice Recorder & 3-Element Structurer", () => {
  it("starts synchronously (<40ms) from prewarmed capabilities, enables interimResults, handles tap vs hold, Alt+V IME guard, and typed errors", async () => {
    apiMocks.fetchVoiceCapabilities.mockResolvedValue({
      stt_configured: false,
      tts_configured: false,
      tts_free_fallback: false,
      stt_tier: "browser_fallback",
    });
    (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition =
      FakeSpeechRecognition;

    await prewarmVoiceCapabilities(true);
    const onTranscript = vi.fn();
    const { result } = renderHook(() =>
      useVoiceRecorder(onTranscript, { enableAltV: true }),
    );

    const t0 = performance.now();
    await act(async () => {
      await result.current.start();
    });
    const elapsedMs = performance.now() - t0;
    expect(elapsedMs).toBeLessThan(40);
    expect(result.current.state).toBe("recording");

    const rec = FakeSpeechRecognition.instances[0];
    expect(rec).toBeDefined();
    expect(rec.interimResults).toBe(true);

    // Simulate interim + final transcript
    act(() => {
      rec.onresult?.({
        resultIndex: 0,
        results: [
          { isFinal: false, 0: { transcript: "正在思考" } },
          { isFinal: true, 0: { transcript: "洛必达法则适用条件" } },
        ],
      });
    });
    expect(result.current.interimTranscript).toBe("正在思考");
    expect(onTranscript).toHaveBeenCalledWith("洛必达法则适用条件");

    // Stop and verify tap (<250ms) keeps recording while hold (>=250ms) stops on release
    act(() => {
      result.current.stop();
    });
    expect(result.current.state).toBe("idle");

    const nowSpy = vi.spyOn(Date, "now");
    nowSpy.mockReturnValue(1000);
    await act(async () => {
      result.current.handlePointerDown({ pointerType: "mouse", button: 0 });
      await Promise.resolve();
    });
    expect(result.current.state).toBe("recording");
    nowSpy.mockReturnValue(1100); // 100ms tap
    act(() => {
      result.current.handlePointerUp();
    });
    expect(result.current.state).toBe("recording");

    // Tap again stops recording
    nowSpy.mockReturnValue(1200);
    act(() => {
      result.current.handlePointerDown({ pointerType: "mouse", button: 0 });
    });
    nowSpy.mockReturnValue(1250);
    act(() => {
      result.current.handlePointerUp();
    });
    expect(result.current.state).toBe("idle");

    // Hold >=250ms stops immediately on pointerUp
    nowSpy.mockReturnValue(2000);
    await act(async () => {
      result.current.handlePointerDown({ pointerType: "mouse", button: 0 });
      await Promise.resolve();
    });
    expect(result.current.state).toBe("recording");
    nowSpy.mockReturnValue(2300); // 300ms hold
    act(() => {
      result.current.handlePointerUp();
    });
    expect(result.current.state).toBe("idle");
    nowSpy.mockRestore();

    // Alt+V blocked when isComposing=true, works when isComposing=false
    await act(async () => {
      window.dispatchEvent(
        new KeyboardEvent("keydown", {
          key: "v",
          altKey: true,
          isComposing: true,
          bubbles: true,
        }),
      );
      await Promise.resolve();
    });
    expect(result.current.state).toBe("idle");

    await act(async () => {
      window.dispatchEvent(
        new KeyboardEvent("keydown", {
          key: "v",
          altKey: true,
          isComposing: false,
          bubbles: true,
        }),
      );
      await Promise.resolve();
    });
    expect(result.current.state).toBe("recording");

    // Typed i18n error code when browser recognition hits network error
    act(() => {
      const latestRec = FakeSpeechRecognition.instances.at(-1);
      latestRec?.onerror?.({ error: "network" });
    });
    expect(result.current.errorCode).toBe("stt_network");
    expect(result.current.error).toContain("语音");
  });

  it("reports stt_not_configured when neither server STT nor SpeechRecognition is available", async () => {
    apiMocks.fetchVoiceCapabilities.mockResolvedValue({
      stt_configured: false,
      tts_configured: false,
      tts_free_fallback: false,
      stt_tier: "none",
    });
    await prewarmVoiceCapabilities(true);
    const { result } = renderHook(() => useVoiceRecorder(vi.fn()));
    await act(async () => {
      await result.current.start();
    });
    expect(result.current.errorCode).toBe("stt_not_configured");
    expect(result.current.error).toContain("语音识别");
  });

  it("renders VoiceStructurePopover for >=18 ZH chars, formats 3 elements, and undoes to raw transcript", async () => {
    expect(shouldOfferVoiceStructure("短句")).toBe(false);
    expect(shouldOfferVoiceStructure("我已知函数连续请问怎么证明存在零点呢我想知道具体步骤")).toBe(false);
    const longTranscript =
      "函数在闭区间连续但是我不知道怎么构造辅助函数去证明它一定存在零点";
    expect(shouldOfferVoiceStructure(longTranscript)).toBe(true);

    const onApplyText = vi.fn();
    const onDismiss = vi.fn();
    render(
      <VoiceStructurePopover
        transcript={longTranscript}
        language="zh"
        onApplyText={onApplyText}
        onDismiss={onDismiss}
      />,
    );

    fireEvent.click(screen.getByTestId("voice-structure-organize-btn"));
    await waitFor(() =>
      expect(screen.getByTestId("voice-structure-popover")).toBeInTheDocument(),
    );
    expect(screen.getByText("函数在闭区间连续")).toBeInTheDocument();
    expect(screen.getByText("不知道怎么构造辅助函数")).toBeInTheDocument();
    expect(screen.getByText("证明存在零点")).toBeInTheDocument();
    expect(onApplyText).toHaveBeenCalledWith(
      "我已知：函数在闭区间连续\n卡点：不知道怎么构造辅助函数\n目标：证明存在零点",
    );

    fireEvent.click(screen.getByTestId("voice-structure-undo-btn"));
    expect(onApplyText).toHaveBeenLastCalledWith(longTranscript);
  });
});

describe("M1 CognitiveBandOnboardingStrip", () => {
  it("supports 3-card radiogroup, arrow-key roving focus, foundational junior/senior toggle, skip, and instant save", async () => {
    const onComplete = vi.fn();
    render(
      <CognitiveBandOnboardingStrip
        initialSummary={{
          initialized: false,
          cognitive_band: "undergrad_exam",
          sub_band: "default",
          ui_surface_preset: "exam_prep",
          show_all_pro_tools: false,
          focus_spoiler_lock: false,
          auto_adapt_mastery: true,
          has_workspace_override: false,
          source_scope: "default",
        }}
        onComplete={onComplete}
      />,
    );

    const radioGroup = screen.getAllByRole("radiogroup")[0];
    expect(radioGroup).toBeInTheDocument();

    const foundationalBtn = screen.getByTestId("cognitive-band-card-foundational");
    const undergradBtn = screen.getByTestId("cognitive-band-card-undergrad_exam");
    const researchBtn = screen.getByTestId("cognitive-band-card-research_pro");

    // Arrow-key navigation moves DOM focus cleanly across cards
    foundationalBtn.focus();
    fireEvent.keyDown(foundationalBtn, { key: "ArrowRight" });
    expect(document.activeElement).toBe(undergradBtn);
    fireEvent.keyDown(undergradBtn, { key: "ArrowRight" });
    expect(document.activeElement).toBe(researchBtn);
    fireEvent.keyDown(researchBtn, { key: "Home" });
    expect(document.activeElement).toBe(foundationalBtn);

    // Selecting foundational expands inline junior/senior sub-band toggle and instant-saves
    fireEvent.click(foundationalBtn);
    await waitFor(() =>
      expect(apiMocks.saveLearningProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          scope: "account",
          initialized: true,
          cognitive_band: "foundational",
          sub_band: "junior_high",
        }),
        undefined,
      ),
    );
    expect(screen.getByTestId("cognitive-subband-toggle")).toBeInTheDocument();

    // Selecting senior_high inside foundational instant-saves sub_band
    fireEvent.click(screen.getByTestId("cognitive-subband-senior_high"));
    await waitFor(() =>
      expect(apiMocks.saveLearningProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          scope: "account",
          initialized: true,
          cognitive_band: "foundational",
          sub_band: "senior_high",
        }),
        undefined,
      ),
    );

    // Skipping sets initialized: true, cognitive_band: null
    vi.useFakeTimers();
    fireEvent.click(screen.getByTestId("cognitive-onboarding-skip"));
    await act(async () => {
      await Promise.resolve();
    });
    expect(apiMocks.saveLearningProfile).toHaveBeenLastCalledWith(
      expect.objectContaining({
        scope: "account",
        initialized: true,
        cognitive_band: null,
        sub_band: "default",
      }),
      undefined,
    );
    act(() => {
      vi.advanceTimersByTime(220);
    });
    expect(onComplete).toHaveBeenCalledWith("skipped", null);
  });
});

describe("M1 TurnPostActionBar C4 Mutual Exclusion, Focus Lock, Transport & Hydration", () => {
  const longAnswer =
    "我们从核心定理出发分步推导：首先检查函数在闭区间上的连续性条件，然后利用介值定理构造辅助函数并在端点处比较符号变化，从而确定零点存在。".repeat(
      2,
    );

  it("enforces feynman_invite single button and suppresses micro-check and pace bars", () => {
    const onPedagogyAction = vi.fn();
    const meta: TurnPedagogyMeta = {
      stage: "feynman_invite",
      effective_band: "foundational",
      pace_delta: 0,
    };

    render(
      <TurnPostActionBar
        userPrompt="讲一下拉格朗日中值定理"
        assistantAnswer="先用你自己的话猜猜它的几何意义？"
        isLastAssistant
        turnPedagogyMeta={meta}
        onPedagogyAction={onPedagogyAction}
      />,
    );

    expect(screen.getByTestId("feynman-invite-bar")).toBeInTheDocument();
    expect(screen.getByTestId("feynman-skip-direct-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("one-bite-action-bar")).toBeNull();
    expect(screen.queryByTestId("guided-followup-bar")).toBeNull();
    expect(screen.queryByTestId("turn-closed-loop-bar")).toBeNull();

    fireEvent.click(screen.getByTestId("feynman-skip-direct-btn"));
    expect(onPedagogyAction).toHaveBeenCalledWith(
      expect.objectContaining({
        prompt: expect.stringContaining("讲一下拉格朗日中值定理"),
        pedagogyTurn: { feynman_action: "skip_direct" },
      }),
    );
  });

  it("cannot dispatch step 13 from stale history", () => {
    render(
      <TurnPostActionBar
        userPrompt="继续"
        assistantAnswer={longAnswer}
        isLastAssistant
        turnPedagogyMeta={{ stage: "one_bite_step", one_bite_has_more: true, one_bite_step_index: 12 }}
        onPedagogyAction={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("one-bite-continue-btn")).toBeNull();
  });

  it("enforces one_bite_has_more [继续下一块] + [一次讲完] mutual exclusion", () => {
    const onPedagogyAction = vi.fn();
    const meta: TurnPedagogyMeta = {
      stage: "one_bite_step",
      one_bite_has_more: true,
      one_bite_step_index: 1,
      next_bite_label: "第2步：构造辅助函数",
    };

    render(
      <TurnPostActionBar
        userPrompt="讲一下拉格朗日中值定理"
        assistantAnswer={longAnswer}
        isLastAssistant
        turnPedagogyMeta={meta}
        onPedagogyAction={onPedagogyAction}
      />,
    );

    expect(screen.getByTestId("one-bite-action-bar")).toBeInTheDocument();
    expect(screen.queryByTestId("feynman-invite-bar")).toBeNull();
    expect(screen.queryByTestId("guided-followup-bar")).toBeNull();
    expect(screen.queryByTestId("turn-closed-loop-bar")).toBeNull();

    fireEvent.click(screen.getByTestId("one-bite-continue-btn"));
    expect(onPedagogyAction).toHaveBeenCalledWith({
      prompt: "第2步：构造辅助函数",
      pedagogyTurn: { one_bite_action: "continue", one_bite_step_index: 2 },
    });

    fireEvent.click(screen.getByTestId("one-bite-expand-all-btn"));
    expect(onPedagogyAction).toHaveBeenCalledWith(
      expect.objectContaining({
        pedagogyTurn: { one_bite_action: "expand_all" },
      }),
    );
  });

  it("handles bidirectional pace controls with aria-disabled at ±2, InlineAlert suggestion, analogy lens in overflow, and paper/research_pro micro-check folding", async () => {
    const onPedagogyAction = vi.fn();
    const { rerender } = render(
      <TurnPostActionBar
        userPrompt="解释一下特征值分解的几何意义是什么"
        assistantAnswer={longAnswer}
        isLastAssistant
        materialKind="paper"
        turnPedagogyMeta={{
          stage: "direct",
          effective_band: "research_pro",
          pace_delta: -2,
          suggest_default_update: true,
          suggested_direction: "simpler",
        }}
        onPedagogyAction={onPedagogyAction}
      />,
    );

    const simplerBtn = screen.getByTestId("pace-simpler-btn");
    const tighterBtn = screen.getByTestId("pace-tighter-btn");
    expect(simplerBtn).toHaveAttribute("aria-disabled", "true");
    expect(tighterBtn).not.toHaveAttribute("aria-disabled");

    // Disabled simpler click must not fire action; tighter fires +1
    fireEvent.click(simplerBtn);
    expect(onPedagogyAction).not.toHaveBeenCalled();
    fireEvent.click(tighterBtn);
    expect(onPedagogyAction).toHaveBeenCalledWith(
      expect.objectContaining({
        pedagogyTurn: { pace_delta_step: 1 },
      }),
    );

    // InlineAlert suggestion saves workspace override
    const alert = screen.getByTestId("pace-suggest-default-alert");
    expect(alert).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("pace-offer-update-btn"));
    await waitFor(() =>
      expect(apiMocks.saveLearningProfile).toHaveBeenCalledWith(
        expect.objectContaining({ scope: "workspace" }),
        undefined,
      ),
    );

    // research_pro / paper folds TurnMicroCheckBar triggers into ⋯ menu and hides mistake capture on paper
    expect(screen.queryByTestId("turn-micro-check-trigger")).toBeNull();
    fireEvent.click(screen.getByTestId("turn-pedagogy-more-btn"));
    expect(screen.getByTestId("turn-pedagogy-more-menu")).toBeInTheDocument();
    expect(screen.getByTestId("turn-analogy-lens-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("capture-turn-mistake-btn")).toBeNull();

    fireEvent.click(screen.getByTestId("turn-analogy-lens-btn"));
    expect(onPedagogyAction).toHaveBeenLastCalledWith(
      expect.objectContaining({
        pedagogyTurn: expect.objectContaining({ cognitive_lens: "analogy" }),
      }),
    );

    // Check upper boundary +2 disables tighter button
    rerender(
      <TurnPostActionBar
        userPrompt="解释一下特征值分解的几何意义是什么"
        assistantAnswer={longAnswer}
        isLastAssistant
        turnPedagogyMeta={{
          stage: "direct",
          effective_band: "undergrad_exam",
          pace_delta: 2,
        }}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.getByTestId("pace-tighter-btn")).toHaveAttribute("aria-disabled", "true");
  });

  it("keeps the disclosure keyboard accessible without a second task for a short reply", () => {
    const onToggle = vi.fn();
    render(
      <RuntimeTurnGuardBanner
        guard={{
          turn_id: "turn_1",
          session_id: "sess_1",
          assistant_message_id: 2,
          pedagogy_mode: "try_first",
          is_first_turn: true,
          student_tried_first: false,
          leaked: true,
          leak_fold_char_offset: 20,
          followup_question: "先试着写出第一步？",
          tutor_consistency: "consistent",
          student_attempt_graded: false,
          student_attempt_correct: null,
          knowledge_point: "积分",
          full_content: "完整推导",
        }}
        unfolded={false}
        onToggleUnfold={onToggle}
        onPrefillComposer={vi.fn()}
        turnPedagogyMeta={{ stage: "coach", suppress_followup_suggestions: true }}
        trustPostureMeta={{ consistency_status: "mismatch" }}
      />,
    );
    expect(screen.queryByTestId("runtime-leak-try-step-btn")).toBeNull();
    expect(screen.queryByTestId("runtime-leak-followup")).toBeNull();
    const toggle = screen.getByTestId("runtime-leak-unfold-btn");
    expect(toggle.tagName).toBe("BUTTON");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(onToggle).toHaveBeenCalledOnce();
    expect(screen.getByTestId("tutor-consistency-warning")).toBeInTheDocument();
  });

  it("renders Focus Lock card with aria-expanded and triggers mismatch warning on trustPostureMeta.consistency_status === 'mismatch'", () => {
    const onToggle = vi.fn();
    const { rerender } = render(
      <RuntimeTurnGuardBanner
        guard={{
          turn_id: "turn_1",
          session_id: "sess_1",
          assistant_message_id: 2,
          pedagogy_mode: "try_first",
          is_first_turn: true,
          student_tried_first: false,
          leaked: true,
          leak_fold_char_offset: 20,
          followup_question: "先试着写出第一步？",
          tutor_consistency: "consistent",
          student_attempt_graded: false,
          student_attempt_correct: null,
          knowledge_point: "积分",
          full_content: "完整推导",
        }}
        unfolded={false}
        onToggleUnfold={onToggle}
        turnPedagogyMeta={{ stage: "direct" }}
        trustPostureMeta={{ consistency_status: "mismatch", consistency_warning: "推导前后矛盾" }}
      />,
    );

    expect(screen.getByTestId("runtime-leak-fold-card")).toBeInTheDocument();
    expect(screen.getByTestId("runtime-leak-unfold-btn")).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByTestId("tutor-consistency-warning")).toHaveTextContent("推导前后矛盾");

    // Also works with trustPostureMeta alone (guard omitted)
    rerender(
      <RuntimeTurnGuardBanner
        unfolded={true}
        onToggleUnfold={onToggle}
        trustPostureMeta={{ consistency_status: "mismatch", consistency_warning: "结论不一致" }}
      />,
    );
    expect(screen.queryByTestId("runtime-leak-fold-card")).toBeNull();
    expect(screen.getByTestId("tutor-consistency-warning")).toHaveTextContent("结论不一致");
  });

  it("dispatches STREAM_EVENT on done without usage_summary when turn_pedagogy_meta or trust_posture_meta is present, and preserves metadata on hydration reload", () => {
    const dispatch = vi.fn();
    let capturedOnEvent: ((event: Record<string, unknown>) => void) | null = null;
    const refs: AdapterRuntimeRefs = {
      stateRef: {
        current: {
          ...initialState,
          sessions: {
            sess_m1: {
              ...createSessionEntry("sess_m1", "sess_m1"),
              isStreaming: true,
              status: "running",
              activeTurnId: "turn_m1",
              lastSeq: 1,
              updatedAt: 0,
            },
          },
        },
      },
      runtimeGeneration: { current: 1 },
      runnersRef: {
        current: new Map<string, RunnerRecord>([
          [
            "sess_m1",
            {
              key: "sess_m1",
              workspace: "",
              client: {
                disconnect: vi.fn(),
                send: vi.fn(),
                sendAwaitingAck: vi.fn(),
              } as unknown as RunnerRecord["client"],
            },
          ],
        ]),
      },
      runtimeTimers: createChatTimers(),
      draftCounterRef: { current: 0 },
      pendingRegenerateRef: { current: new Map() },
      pendingResendRef: { current: new Map() },
      pendingSubmissionIdsRef: { current: new Map() },
      resolvingResendRef: { current: new Set() },
      resumedParkedTurnsRef: { current: new Set() },
      traceCacheRef: { current: new TraceCache() },
      traceRequestsRef: { current: new Map() },
      loadSessionRef: { current: null },
    };

    const { result } = renderHook(() => useChatTransport({ dispatch, refs }));
    const doneEvent = {
      type: "done",
      turn_id: "turn_m1",
      content: "",
      metadata: {
        status: "completed",
        user_message_id: 10,
        assistant_message_id: 11,
        turn_pedagogy_meta: {
          stage: "one_bite_step",
          one_bite_has_more: true,
          one_bite_step_index: 1,
        },
        trust_posture_meta: {
          consistency_status: "consistent",
          posture: "verified",
        },
      },
    };
    capturedOnEvent = (ev) => result.current.handleRunnerEvent("sess_m1", ev as never);
    act(() => {
      capturedOnEvent?.(doneEvent);
    });

    expect(dispatch).toHaveBeenCalledWith({
      type: "STREAM_EVENT",
      key: "sess_m1",
      event: doneEvent,
    });
    expect(dispatch).toHaveBeenCalledWith({
      type: "RECONCILE_TURN",
      key: "sess_m1",
      turnId: "turn_m1",
      userMessageId: 10,
      assistantMessageId: 11,
    });

    // Reload hydration parity: metadata.turn_pedagogy_meta + trust_posture_meta + request_snapshot.pedagogyTurn
    const hydrated = hydrateSessionMessages([
      {
        id: 10,
        session_id: "sess_m1",
        role: "user",
        content: "继续下一块",
        events: [],
        attachments: [],
        created_at: 1732838400,
        metadata: {
          request_snapshot: {
            content: "继续下一块",
            pedagogyTurn: { one_bite_action: "continue", one_bite_step_index: 2 },
          },
        },
      },
      {
        id: 11,
        session_id: "sess_m1",
        role: "assistant",
        content: "第2块讲解内容",
        events: [],
        attachments: [],
        created_at: 1732838401,
        parent_message_id: 10,
        metadata: {
          turn_pedagogy_meta: {
            stage: "one_bite_step",
            one_bite_has_more: false,
            one_bite_step_index: 2,
          },
          trust_posture_meta: {
            consistency_status: "mismatch",
            consistency_warning: "存在偏差",
          },
        },
      },
    ]);

    expect(hydrated).toHaveLength(2);
    expect(hydrated[0].requestSnapshot?.pedagogyTurn).toEqual({
      one_bite_action: "continue",
      one_bite_step_index: 2,
    });
    expect(hydrated[1].turnPedagogyMeta).toEqual({
      stage: "one_bite_step",
      one_bite_has_more: false,
      one_bite_step_index: 2,
    });
    expect(hydrated[1].trustPostureMeta).toEqual({
      consistency_status: "mismatch",
      consistency_warning: "存在偏差",
    });
  });
});
