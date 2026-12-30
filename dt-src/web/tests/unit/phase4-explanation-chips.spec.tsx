import React from "react";
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";
import {
  TurnPostActionBar,
  type ExplanationMove,
  type PedagogyTurnWithExplanationMove,
  type TurnPedagogyActionPayload,
} from "@/features/chat/messages/TurnPostActionBar";
import { createChatTimers } from "@/features/chat/model/chat-timers";
import { useChatTurnActions } from "@/features/chat/adapter/useChatTurnActions";
import { createSessionEntry, initialState } from "@/features/chat/adapter/reducer";
import { TraceCache } from "@/features/chat/trace/memory";
import type { AdapterRuntimeRefs, RunnerRecord } from "@/features/chat/adapter/types";
import { buildStartTurnInput } from "@/features/chat/controllers/buildStartTurnInput";
import { useReadingAskActions } from "@/components/reading/workspace/useReadingAskActions";
import { READER_ASK_EVENT } from "@/components/reading/ReaderPane";

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="mock-md">{content}</div>,
}));

vi.mock("@/components/common/preload-rich-markdown", () => ({
  preloadRichMarkdownRenderer: vi.fn(() => Promise.resolve()),
}));

const SUBSTANTIVE_ANSWER =
  "拉格朗日中值定理说明：只要函数在闭区间上连续、在开区间内可导，就一定能找到至少一个中间点，使该点处的瞬时变化率恰好等于区间两端的平均变化率。".repeat(
    2,
  );

const EXPECTED_CHIPS: Array<{
  move: ExplanationMove;
  label: string;
}> = [
  { move: "plain_analogy", label: "再说人话一点" },
  { move: "counterexample", label: "举个反例" },
  { move: "why_invent", label: "为什么要发明它" },
  { move: "strict_textbook", label: "教材原文严谨版" },
];

describe("Phase 4 Track 4C · M2 Explanation Refinement Chips", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    localStorage.clear();
    const i18nInstance = initI18n("zh");
    await ensureLanguage("zh");
    await i18nInstance.changeLanguage("zh");
  });

  afterEach(() => {
    cleanup();
  });

  it("renders all 4 refinement chips on substantive last assistant replies with turnPedagogyMeta and dispatches exact explanation_move", () => {
    const onPedagogyAction = vi.fn<(action: TurnPedagogyActionPayload) => void>();

    render(
      <TurnPostActionBar
        userPrompt="讲一下拉格朗日中值定理"
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        turnPedagogyMeta={{ stage: "direct", effective_band: "undergrad_exam", pace_delta: 0 }}
        onPedagogyAction={onPedagogyAction}
      />,
    );

    const bar = screen.getByTestId("explanation-refinement-bar");
    expect(bar).toBeInTheDocument();
    expect(bar).toHaveAttribute("role", "group");
    expect(bar).toHaveAttribute("aria-label", "讲解微调");
    expect(bar).toHaveAttribute("data-study-actions", "");

    // Invariant: refinement bar MUST be a sibling outside turn-post-action-bar
    const postActionBar = screen.getByTestId("turn-post-action-bar");
    expect(postActionBar.contains(bar)).toBe(false);

    const buttons = bar.querySelectorAll("button");
    expect(buttons).toHaveLength(4);

    for (const { move, label } of EXPECTED_CHIPS) {
      const chip = screen.getByTestId(`explanation-chip-${move}`);
      expect(chip).toHaveTextContent(label);
      fireEvent.click(chip);
      expect(onPedagogyAction).toHaveBeenLastCalledWith({
        prompt: expect.any(String),
        pedagogyTurn: { explanation_move: move },
      });
      const lastArg = onPedagogyAction.mock.calls.at(-1)?.[0];
      expect(lastArg?.prompt.trim().length).toBeGreaterThan(10);
    }
    expect(onPedagogyAction).toHaveBeenCalledTimes(4);
  });

  it("renders all 4 chips in legacy mode (turnPedagogyMeta omitted) while preserving guided-followup-bar 2-button invariant and onSendFollowup fallback", () => {
    const onSendFollowup = vi.fn<(prompt: string) => void>();

    render(
      <TurnPostActionBar
        userPrompt="什么是条件概率"
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        onSendFollowup={onSendFollowup}
      />,
    );

    const postActionBar = screen.getByTestId("turn-post-action-bar");
    const followupBar = screen.getByTestId("guided-followup-bar");
    const refinementBar = screen.getByTestId("explanation-refinement-bar");

    expect(followupBar.querySelectorAll("button")).toHaveLength(2);
    expect(postActionBar.contains(refinementBar)).toBe(false);
    expect(refinementBar.querySelectorAll("button")).toHaveLength(4);

    for (const { move } of EXPECTED_CHIPS) {
      fireEvent.click(screen.getByTestId(`explanation-chip-${move}`));
    }
    expect(onSendFollowup).toHaveBeenCalledTimes(4);
    for (const call of onSendFollowup.mock.calls) {
      expect(call[0].trim().length).toBeGreaterThan(10);
    }
  });

  it("renders refinement chips in legacy mode when only onPedagogyAction is provided without onSendFollowup", () => {
    const onPedagogyAction = vi.fn<(action: TurnPedagogyActionPayload) => void>();

    render(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        onPedagogyAction={onPedagogyAction}
      />,
    );

    expect(screen.queryByTestId("guided-followup-bar")).toBeNull();
    const refinementBar = screen.getByTestId("explanation-refinement-bar");
    expect(refinementBar.querySelectorAll("button")).toHaveLength(4);

    fireEvent.click(screen.getByTestId("explanation-chip-plain_analogy"));
    expect(onPedagogyAction).toHaveBeenCalledWith({
      prompt: expect.any(String),
      pedagogyTurn: { explanation_move: "plain_analogy" },
    });
  });

  it("renders at exact threshold length 120 and suppresses below 120", () => {
    const onPedagogyAction = vi.fn();
    const atBoundary = "微积分基本定理建立了定积分与原函数之间的精确联系，使我们能通过求原函数在区间端点处的差值来计算面积与累积量。".padEnd(
      120,
      "。",
    );
    expect(atBoundary.length).toBe(120);

    const { rerender } = render(
      <TurnPostActionBar
        assistantAnswer={atBoundary}
        isLastAssistant
        turnPedagogyMeta={{ stage: "direct" }}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.getByTestId("explanation-refinement-bar")).toBeInTheDocument();

    rerender(
      <TurnPostActionBar
        assistantAnswer={atBoundary.slice(0, 119)}
        isLastAssistant
        turnPedagogyMeta={{ stage: "direct" }}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();
  });

  it("suppresses refinement chips on historical turns, inline cards, interactive choices, mastery questions, compactActions, C4 exclusive modes, and gated capabilities", () => {
    const onPedagogyAction = vi.fn();

    // 1) isLastAssistant={false} -> keeps single overflow button in turn-post-action-bar and hides refinement chips
    const { rerender, container } = render(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant={false}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();
    expect(screen.getByTestId("turn-post-action-bar").querySelectorAll("button")).toHaveLength(1);

    // 2) hasInlineCards={true}
    rerender(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        hasInlineCards
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(container.firstChild).toBeNull();

    // 3) hasInteractiveChoices (A. / B.)
    rerender(
      <TurnPostActionBar
        assistantAnswer={`${SUBSTANTIVE_ANSWER}\n\n请选择下一步验证方式：\nA. 检查连续性条件\nB. 检查可导性条件`}
        isLastAssistant
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(container.firstChild).toBeNull();

    // 4) hasMasteryQuestion={true}
    rerender(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        hasMasteryQuestion
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();

    // 5) compactActions={true}
    rerender(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        compactActions
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();

    // 6) feynman_invite C4 exclusive
    rerender(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        turnPedagogyMeta={{ stage: "feynman_invite" }}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.getByTestId("feynman-invite-bar")).toBeInTheDocument();
    expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();

    // 7) one_bite_has_more C4 exclusive
    rerender(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        turnPedagogyMeta={{ stage: "one_bite_step", one_bite_has_more: true, one_bite_step_index: 1 }}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.getByTestId("one-bite-action-bar")).toBeInTheDocument();
    expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();

    // 8) capability = quiz | mastery_path | video_lesson
    for (const capability of ["quiz", "mastery_path", "video_lesson"] as const) {
      rerender(
        <TurnPostActionBar
          assistantAnswer={SUBSTANTIVE_ANSWER}
          isLastAssistant
          capability={capability}
          onPedagogyAction={onPedagogyAction}
        />,
      );
      expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();
    }
  });

  it("exposes zero developer jargon or internal codes in visible chip text and aria-label", () => {
    render(
      <TurnPostActionBar
        assistantAnswer={SUBSTANTIVE_ANSWER}
        isLastAssistant
        turnPedagogyMeta={{ stage: "direct" }}
        onPedagogyAction={vi.fn()}
      />,
    );

    const bar = screen.getByTestId("explanation-refinement-bar");
    const visiblePieces = [
      bar.getAttribute("aria-label") ?? "",
      ...Array.from(bar.querySelectorAll("button")).flatMap((btn) => [
        btn.textContent ?? "",
        btn.getAttribute("aria-label") ?? "",
        btn.getAttribute("title") ?? "",
      ]),
    ];

    const forbidden = [
      "plain_analogy",
      "counterexample",
      "why_invent",
      "strict_textbook",
      "explanation_move",
      "KST",
      "BKT",
      "FSRS",
      "/api/",
    ];

    for (const text of visiblePieces) {
      for (const token of forbidden) {
        expect(text).not.toContain(token);
      }
      expect(text).not.toMatch(/\b[a-z]+_[a-z]+\b/);
    }
  });

  it("preserves explanation_move end-to-end in buildStartTurnInput, useChatTurnActions live send, and replaySnapshot", async () => {
    const commandFromBuilder = buildStartTurnInput({
      content: "请给出一个反例",
      pedagogyTurn: { explanation_move: "counterexample" } as PedagogyTurnWithExplanationMove,
    });
    expect(commandFromBuilder.pedagogy_turn).toEqual({
      explanation_move: "counterexample",
    });

    const dispatch = vi.fn();
    const sendThroughRunner = vi.fn().mockResolvedValue(true);
    const sessionKey = "draft_m2_test";
    const refs: AdapterRuntimeRefs = {
      stateRef: {
        current: {
          ...initialState,
          selectedKey: sessionKey,
          sessions: {
            [sessionKey]: createSessionEntry(sessionKey, "sess_m2"),
          },
        },
      },
      runtimeGeneration: { current: 1 },
      runnersRef: { current: new Map<string, RunnerRecord>() },
      runtimeTimers: createChatTimers(),
      draftCounterRef: { current: 1 },
      pendingRegenerateRef: { current: new Map() },
      pendingResendRef: { current: new Map() },
      pendingSubmissionIdsRef: { current: new Map() },
      resolvingResendRef: { current: new Set() },
      resumedParkedTurnsRef: { current: new Set() },
      traceCacheRef: { current: new TraceCache() },
      traceRequestsRef: { current: new Map() },
      loadSessionRef: { current: null },
    };

    const ensureRunner = vi.fn().mockReturnValue({
      key: sessionKey,
      workspace: "",
      client: {
        disconnect: vi.fn(),
        send: vi.fn(),
        sendAwaitingAck: vi.fn(),
      },
    } as unknown as RunnerRecord);

    const { result } = renderHook(() =>
      useChatTurnActions({
        dispatch,
        refs,
        makeDraftKey: () => sessionKey,
        ensureRunner,
        sendThroughRunner,
        loadSession: vi.fn(),
      }),
    );

    const movePayload: PedagogyTurnWithExplanationMove = {
      explanation_move: "why_invent",
    };

    await act(async () => {
      await result.current.sendMessage(
        "为什么要发明它",
        undefined,
        undefined,
        undefined,
        undefined,
        { pedagogyTurn: movePayload },
      );
    });

    expect(sendThroughRunner).toHaveBeenCalledTimes(1);
    const liveCommand = sendThroughRunner.mock.calls[0]?.[1];
    expect(liveCommand.pedagogy_turn).toEqual({ explanation_move: "why_invent" });

    const addUserAction = dispatch.mock.calls
      .map((call) => call[0])
      .find((action) => action?.type === "ADD_USER_MSG");
    expect(addUserAction?.requestSnapshot?.pedagogyTurn).toEqual({
      explanation_move: "why_invent",
    });

    // Replay using the captured requestSnapshot preserves explanation_move
    await act(async () => {
      await result.current.sendMessage(
        "为什么要发明它",
        undefined,
        undefined,
        undefined,
        undefined,
        { requestSnapshotOverride: addUserAction.requestSnapshot },
      );
    });

    expect(sendThroughRunner).toHaveBeenCalledTimes(2);
    const replayCommand = sendThroughRunner.mock.calls[1]?.[1];
    expect(replayCommand.pedagogy_turn).toEqual({ explanation_move: "why_invent" });
  });

  it("preserves explanation_move and explanationMove in useReadingAskActions while keeping prefillOnly zero-send guard intact", () => {
    const sendMessage = vi.fn();
    const toggleCompanion = vi.fn();
    const setSelection = vi.fn();
    const prefill = vi.fn();
    const prefillInputRef = { current: prefill };
    const rafSpy = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      cb(0);
      return 1;
    });

    renderHook(() =>
      useReadingAskActions({
        getActiveLocator: () => 12,
        linkedSessionIds: ["sess_r1"],
        activeCapability: "reading",
        isStreaming: false,
        sendMessage,
        toggleCompanion,
        setSelection,
        prefillInputRef,
        quizLabel: "Quiz",
      }),
    );

    // 1) detail.pedagogyTurn.explanation_move passthrough
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            quote: "柯西中值定理",
            locator: 12,
            prompt: "再说人话一点",
            pedagogyTurn: { explanation_move: "plain_analogy" },
          },
        }),
      );
    });

    expect(sendMessage).toHaveBeenNthCalledWith(
      1,
      "再说人话一点",
      undefined,
      { auto_reading_action: true },
      undefined,
      ["sess_r1"],
      { pedagogyTurn: { explanation_move: "plain_analogy" } },
    );

    // 2) detail.explanationMove merged cleanly with detail.pedagogyTurn
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            quote: "柯西中值定理",
            locator: 12,
            prompt: "教材原文严谨版",
            pedagogyTurn: { pace_delta_step: -1 },
            explanationMove: "strict_textbook",
          },
        }),
      );
    });

    expect(sendMessage).toHaveBeenNthCalledWith(
      2,
      "教材原文严谨版",
      undefined,
      { auto_reading_action: true },
      undefined,
      ["sess_r1"],
      { pedagogyTurn: { pace_delta_step: -1, explanation_move: "strict_textbook" } },
    );

    // 3) prefillOnly guard still prevents sendMessage even when explanationMove is passed
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            quote: "f(x)",
            locator: 12,
            prompt: "只预填不发送",
            prefillOnly: true,
            explanationMove: "counterexample",
          },
        }),
      );
    });

    expect(prefill).toHaveBeenCalledWith("只预填不发送");
    expect(sendMessage).toHaveBeenCalledTimes(2);
    rafSpy.mockRestore();
  });
});
