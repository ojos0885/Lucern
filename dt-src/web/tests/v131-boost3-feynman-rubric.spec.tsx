import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearFeynmanDraftStore,
  closeFeynmanRubric,
  dispatchOpenFeynmanRubric,
  FEYNMAN_RUBRIC_OPEN_EVENT,
  FeynmanHost,
  FeynmanVoiceInput,
  type FeynmanRubricResponse,
  type OpenFeynmanRubricDetail,
} from "@/features/feynman";
import { ApiError } from "@/shared/api/errors";
import { FeynmanDefuseCard } from "@/components/learning/practice/FeynmanDefuseChallenge";
import { CompanionFooterSlot } from "@/components/reading/workspace/CompanionFooterSlot";
import { ReviewFeedback } from "@/components/learning/practice/session/ReviewFeedback";
import { DrillTreeNodeCard } from "@/features/drill-tree/components/DrillTreeNodeCard";
import type { DrillTreeNode } from "@/features/drill-tree/model/types";

const mockEvaluate = vi.fn();
const mockVoiceRecorder = vi.fn();

vi.mock("@/features/feynman/feynman-client", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("@/features/feynman/feynman-client")>();
  return {
    ...actual,
    evaluateFeynmanRubric: (...args: unknown[]) => mockEvaluate(...args),
  };
});

vi.mock("@/hooks/useVoiceRecorder", () => ({
  useVoiceRecorder: (...args: unknown[]) => mockVoiceRecorder(...args),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && "count" in opts) return `${key}:${String(opts.count)}`;
      if (opts && "time" in opts) return `${key}:${String(opts.time)}`;
      return key;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
  safeMathSlice: (text: string, max: number) => text.slice(0, max),
}));

vi.mock("@/lib/feedback-experience", () => ({
  useFeedbackPrefs: () => ({ soundEnabled: false }),
}));

vi.mock("@/components/visualize/ObservedVisualStateChip", () => ({
  ObservedVisualStateChip: () => null,
  useObservedVisualState: () => null,
}));

function makeResponse(
  overrides: Partial<FeynmanRubricResponse> = {},
): FeynmanRubricResponse {
  return {
    score: 72,
    tier: "patch",
    covered_points: ["说清了切线斜率等于割线斜率的直观含义"],
    missing_or_wrong_points: ["遗漏关键前提：函数在闭区间 [a,b] 上连续"],
    analogy_feedback: {
      detected: true,
      domain_label: "日常行车运动",
      is_valid: true,
      summary: "区间测速类比直观准确。",
      distortion_warning: "防失真提醒：不可导尖点处定理失效。",
    },
    followup_prompt: "如果函数在区间内有断点，结论还成立吗？",
    scoring_mode: "llm_rubric",
    promoted: false,
    promotion: {
      promoted: false,
      eligible: false,
      target: "none",
      scheduler_engine: "",
      reason: "score_below_threshold",
      next_due_at: null,
      stability_days: null,
      mastery_level: null,
    },
    locale: "zh",
    attempt_number: 1,
    latency_ms: 820,
    degraded_reason: "",
    ...overrides,
  };
}

describe("Boost #3: 100-Point Feynman Rubric Dialog, Voice Fallback & 4 Entry Mounts", () => {
  beforeEach(() => {
    mockEvaluate.mockReset();
    mockVoiceRecorder.mockReset();
    mockVoiceRecorder.mockReturnValue({
      state: "idle",
      error: null,
      errorCode: null,
      interimTranscript: "",
      elapsedSeconds: 0,
      capabilities: { stt_configured: true },
      handleClick: vi.fn(),
    });
    clearFeynmanDraftStore();
    closeFeynmanRubric();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    act(() => {
      closeFeynmanRubric();
    });
    cleanup();
  });

  it("mounts singleton FeynmanHost across duplicates and opens via lucern:open-feynman-rubric", async () => {
    render(
      <>
        <FeynmanHost />
        <FeynmanHost />
      </>,
    );

    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "拉格朗日中值定理",
        entrySource: "mastery_kc",
        pathId: "path-1",
        kcId: "u_calc.m2.k1",
      });
    });

    await waitFor(() => {
      expect(screen.getAllByTestId("feynman-rubric-dialog")).toHaveLength(1);
    });
    expect(screen.getByTestId("feynman-concept-title")).toHaveTextContent(
      "拉格朗日中值定理",
    );
  });

  it("renders <60 retry, 60-79 patch, and >=80 promoted green badge with incremental patch-and-retry", async () => {
    const onPromoted = vi.fn();
    mockEvaluate
      .mockResolvedValueOnce(
        makeResponse({
          score: 70,
          tier: "patch",
          promoted: false,
          attempt_number: 1,
        }),
      )
      .mockResolvedValueOnce(
        makeResponse({
          score: 91,
          tier: "promoted",
          missing_or_wrong_points: [],
          promoted: true,
          promotion: {
            promoted: true,
            eligible: true,
            target: "mastery_path",
            scheduler_engine: "fsrs-6",
            reason: "promoted_fsrs6",
            next_due_at: 1900000000,
            stability_days: 3.2,
            mastery_level: 1.0,
          },
          attempt_number: 2,
        }),
      );

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "拉格朗日中值定理",
        entrySource: "mastery_kc",
        pathId: "path-1",
        kcId: "u_calc.m2.k1",
        onPromoted,
      });
    });

    const textarea = await screen.findByTestId("feynman-explanation-textarea");
    fireEvent.change(textarea, {
      target: { value: "区间内总有一点切线斜率等于两端点割线斜率。" },
    });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("feynman-score-value")).toHaveTextContent("70");
    });
    expect(screen.getByTestId("feynman-tier-badge")).toHaveTextContent(
      "feynmanRubric.tierPatch",
    );
    expect(screen.getByTestId("feynman-covered-card")).toBeInTheDocument();
    expect(screen.getByTestId("feynman-missing-card")).toBeInTheDocument();
    expect(screen.getByTestId("feynman-analogy-distortion")).toHaveTextContent(
      "防失真提醒",
    );
    expect(onPromoted).not.toHaveBeenCalled();

    // Click "Patch missing points & retry" -> preserves draft and displays patch guidance
    fireEvent.click(screen.getByTestId("feynman-patch-retry-btn"));
    expect(screen.getByTestId("feynman-patch-guidance")).toHaveTextContent(
      "闭区间",
    );
    expect(screen.getByTestId("feynman-attempt-badge")).toHaveTextContent(
      "feynmanRubric.attemptBadge:2",
    );
    expect(
      (screen.getByTestId("feynman-explanation-textarea") as HTMLTextAreaElement)
        .value,
    ).toContain("切线斜率");

    // Append missing preconditions and re-submit
    fireEvent.change(screen.getByTestId("feynman-explanation-textarea"), {
      target: {
        value:
          "函数在闭区间 [a,b] 连续、开区间 (a,b) 可导，则存在一点切线斜率等于割线斜率，就像区间测速。",
      },
    });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("feynman-score-value")).toHaveTextContent("91");
    });
    expect(screen.getByTestId("feynman-tier-badge")).toHaveTextContent(
      "feynmanRubric.tierPromoted",
    );
    expect(onPromoted).toHaveBeenCalledTimes(1);
    expect(
      screen.queryByTestId("feynman-patch-retry-btn"),
    ).not.toBeInTheDocument();
    expect(mockEvaluate).toHaveBeenLastCalledWith(
      expect.objectContaining({
        attempt_number: 2,
        previous_explanation: "区间内总有一点切线斜率等于两端点割线斜率。",
        previous_missing_points: ["遗漏关键前提：函数在闭区间 [a,b] 上连续"],
      }),
      undefined,
      expect.any(AbortSignal),
    );
  });

  it("honestly displays offline_heuristic mode and blocks promotion", async () => {
    mockEvaluate.mockResolvedValueOnce(
      makeResponse({
        score: 68,
        tier: "patch",
        scoring_mode: "offline_heuristic",
        promoted: false,
        degraded_reason: "no_llm_configured",
      }),
    );

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({ conceptTitle: "贝叶斯定理" });
    });

    fireEvent.change(await screen.findByTestId("feynman-explanation-textarea"), {
      target: { value: "当证据概率大于零时，用似然度更新先验得到后验概率。" },
    });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));

    await waitFor(() => {
      expect(
        screen.getByTestId("feynman-scoring-mode-badge"),
      ).toHaveAttribute("data-scoring-mode", "offline_heuristic");
    });
    expect(screen.getByTestId("feynman-scoring-mode-badge")).toHaveTextContent(
      "feynmanRubric.modeOfflineHeuristic",
    );
    expect(screen.getByTestId("feynman-promotion-status")).toHaveTextContent(
      "feynmanRubric.promotionBlockedOfflineDesc",
    );
  });

  it("preserves learner draft intact on HTTP 429 and timeout errors (canvas-protection iron rule)", async () => {
    const preciousDraft =
      "我口述了三分钟的完整推导：因为闭区间连续且开区间可导，所以必存在中值点……";
    mockEvaluate
      .mockRejectedValueOnce(
        new ApiError({
          code: "rate_limited",
          retryable: true,
          scope: "runtime",
          status: 429,
          message: "Too Many Requests",
        }),
      )
      .mockRejectedValueOnce(new DOMException("Aborted", "AbortError"));

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({ conceptTitle: "中值定理护画布测试" });
    });

    const textarea = (await screen.findByTestId(
      "feynman-explanation-textarea",
    )) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: preciousDraft } });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("feynman-error-banner")).toHaveTextContent(
        "feynmanRubric.errorRateLimitDraftPreserved",
      );
    });
    expect(textarea.value).toBe(preciousDraft);

    // Trigger timeout via Retry button -> draft MUST STILL be completely intact
    fireEvent.click(screen.getByTestId("feynman-error-retry-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("feynman-error-banner")).toHaveTextContent(
        "feynmanRubric.errorTimeoutDraftPreserved",
      );
    });
    expect(textarea.value).toBe(preciousDraft);
  });

  it("degrades voice input smoothly to text-only hint without error when STT is unconfigured", () => {
    mockVoiceRecorder.mockReturnValue({
      state: "idle",
      error: "STT not configured",
      errorCode: "stt_not_configured",
      interimTranscript: "",
      elapsedSeconds: 0,
      capabilities: { stt_configured: false },
      handleClick: vi.fn(),
    });

    render(<FeynmanVoiceInput onAppendTranscript={vi.fn()} />);
    expect(screen.getByTestId("feynman-voice-fallback-hint")).toHaveTextContent(
      "feynmanRubric.voiceFallbackTextOnly",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByTestId("feynman-voice-notice")).not.toBeInTheDocument();
  });

  it("appends voice dictation transcript without wiping existing draft text", async () => {
    let capturedOnTranscript: ((txt: string) => void) | null = null;
    mockVoiceRecorder.mockImplementation((cb: (txt: string) => void) => {
      capturedOnTranscript = cb;
      return {
        state: "idle",
        error: null,
        errorCode: null,
        interimTranscript: "",
        elapsedSeconds: 0,
        capabilities: { stt_configured: true },
        handleClick: vi.fn(),
      };
    });

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({ conceptTitle: "语音追加测试" });
    });

    const textarea = (await screen.findByTestId(
      "feynman-explanation-textarea",
    )) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "前半句文字草稿。" } });
    expect(capturedOnTranscript).not.toBeNull();
    act(() => {
      capturedOnTranscript?.("后半句语音转写补充。");
    });
    expect(textarea.value).toBe("前半句文字草稿。 后半句语音转写补充。");
  });

  it("renders <60 retry badge cleanly and blocks promotion", async () => {
    mockEvaluate.mockResolvedValueOnce(
      makeResponse({
        score: 25,
        tier: "retry",
        covered_points: [],
        missing_or_wrong_points: ["敷衍回答，缺少前提与因果机制"],
        promoted: false,
      }),
    );

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({ conceptTitle: "敷衍测试" });
    });

    fireEvent.change(await screen.findByTestId("feynman-explanation-textarea"), {
      target: { value: "就是求导嘛" },
    });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("feynman-score-value")).toHaveTextContent("25");
    });
    expect(screen.getByTestId("feynman-tier-badge")).toHaveTextContent(
      "feynmanRubric.tierRetry",
    );
    expect(screen.getByTestId("feynman-patch-retry-btn")).toBeInTheDocument();
  });

  it("wires lightweight trigger buttons across entry hosts without coupling", () => {
    const received: OpenFeynmanRubricDetail[] = [];
    const listener = (ev: Event) => {
      received.push((ev as CustomEvent<OpenFeynmanRubricDetail>).detail);
    };
    window.addEventListener(FEYNMAN_RUBRIC_OPEN_EVENT, listener);

    try {
      // Entry 1: FeynmanDefuseCard
      render(<FeynmanDefuseCard entryId={42} workspaceId="ws-1" />);
      fireEvent.click(screen.getByTestId("feynman-defuse-rubric-btn"));
      expect(received.at(-1)).toMatchObject({
        entryId: 42,
        workspaceId: "ws-1",
        entrySource: "feynman_defuse",
      });

      // Entry 2: DrillTreeNodeCard (child node)
      const childNode: DrillTreeNode = {
        node_id: "n-child-1",
        parent_id: "n-root",
        session_id: "s-1",
        workspace_id: "ws-1",
        material_id: "mat-1",
        page_number: 3,
        depth: 1,
        action_kind: "prereq",
        question: "为什么拉格朗日中值定理需要开区间可导？",
        answer_markdown: "因为不可导尖点处切线不存在。",
        anchor_quote: "f'(c) = (f(b)-f(a))/(b-a)",
        prereq_concepts: [],
        source: "llm",
        status: "ok",
        streaming: false,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      render(
        <DrillTreeNodeCard
          node={childNode}
          allNodes={[childNode]}
          childrenMap={new Map()}
          mode="tree"
          drillInteractive={true}
          language="zh"
          collapsedIds={new Set()}
          activeSiblingByParent={{}}
          expandedAllSiblingsByParent={{}}
          focusedNodeId={null}
          onToggleCollapse={vi.fn()}
          onSelectSibling={vi.fn()}
          onToggleExpandAllSiblings={vi.fn()}
          onFocusNode={vi.fn()}
          onClickPrereq={vi.fn()}
          onRetryNode={vi.fn()}
          onDismissFailedNode={vi.fn()}
          onStopStream={vi.fn()}
          onDeleteSubtree={vi.fn()}
          onExportSubtree={vi.fn()}
          onUpgrade={vi.fn()}
          onRate={vi.fn()}
          onRephrase={vi.fn()}
        />,
      );
      fireEvent.click(screen.getByTestId("drill-feynman-n-child-1"));
      expect(received.at(-1)).toMatchObject({
        conceptTitle: "为什么拉格朗日中值定理需要开区间可导？",
        entrySource: "drill_tree",
      });

      // Entry 3: CompanionFooterSlot section-end checkpoint
      const onOpenSectionFeynman = vi.fn();
      render(
        <CompanionFooterSlot
          sessionKey="s-1"
          isScrolledAway={false}
          isStreaming={false}
          onJumpToBottom={vi.fn()}
          showSectionEndCheckpoint={true}
          scopePageRange={{ pageFrom: 10, pageTo: 15 }}
          onStartCheckpointDrill={vi.fn()}
          onOpenFeynmanRubric={onOpenSectionFeynman}
          onDismissCheckpoint={vi.fn()}
          showNoModelBanner={false}
          onConnectApiKey={vi.fn()}
          onConnectLocal={vi.fn()}
          linkedSessionCount={0}
        />,
      );
      fireEvent.click(screen.getByTestId("reading-section-end-feynman-btn"));
      expect(onOpenSectionFeynman).toHaveBeenCalledTimes(1);

      // Entry 4: ReviewFeedback (mistake review card)
      render(
        <ReviewFeedback
          activeRemediation="none"
          answer="wrong answer"
          answerInputRef={{ current: null }}
          appealBusy={false}
          appealNote=""
          appealOpen={false}
          appealReason="other"
          appealSaved={null}
          busy={false}
          checkMisconception={null}
          checkModality={null}
          checkPrereqRootCause={null}
          confidence={null}
          correct={false}
          entry={{
            id: 77,
            question: "拉格朗日中值定理为何要求开区间可导？",
            section_title: "拉格朗日中值定理",
            knowledge_point_id: "u_calc.m2.k1",
            material_id: "mat-calc-1",
            subject_id: "u_calc",
            question_type: "short_answer",
            options: null,
            correct_answer: "尖点处导数不存在",
            explanation: "闭区间连续、开区间可导。",
            user_answer: null,
            mastery_path_id: null,
            section_id: null,
            question_id: "q-77",
            created_at: 1700000000,
          } as never}
          error=""
          handleSuspendLeech={vi.fn(async () => {})}
          i18n={{ language: "zh" } as never}
          id={77}
          ladderCleared={false}
          language="zh"
          leechSuspending={false}
          multi={false}
          pyodideSandboxReport={null}
          question={null}
          reference={{
            correct_answer: "尖点处导数不存在",
            explanation: "闭区间连续、开区间可导。",
          } as never}
          setActiveRemediation={vi.fn()}
          setAppealNote={vi.fn()}
          setAppealOpen={vi.fn()}
          setAppealReason={vi.fn()}
          setCorrect={vi.fn()}
          setLadderCleared={vi.fn()}
          setRevealed={vi.fn()}
          setTransferVerdict={vi.fn()}
          sourceMaterialHref=""
          submitAppeal={vi.fn(async () => {})}
          t={((k: string) => k) as never}
          workspaceId="ws-review"
        />,
      );
      fireEvent.click(screen.getByTestId("review-feynman-rubric-btn"));
      expect(received.at(-1)).toMatchObject({
        conceptTitle: "拉格朗日中值定理",
        entryId: 77,
        kcId: "u_calc.m2.k1",
        workspaceId: "ws-review",
        entrySource: "mistake_review",
      });
    } finally {
      window.removeEventListener(FEYNMAN_RUBRIC_OPEN_EVENT, listener);
    }
  });

  it("buffers early lucern:open-feynman-rubric dispatches fired before FeynmanHost mounts", async () => {
    // Dispatch BEFORE any FeynmanHost is mounted (simulates click before lazy chunk finishes loading)
    dispatchOpenFeynmanRubric({
      conceptTitle: "预挂载缓冲验证",
      entrySource: "reading_checkpoint",
    });

    render(<FeynmanHost />);
    await waitFor(() => {
      expect(screen.getByTestId("feynman-concept-title")).toHaveTextContent(
        "预挂载缓冲验证",
      );
    });
  });

  it("handles transient 429 offline degradation with dedicated retry button without polluting patch history", async () => {
    mockEvaluate
      .mockResolvedValueOnce(
        makeResponse({
          score: 64,
          tier: "patch",
          scoring_mode: "offline_heuristic",
          promoted: false,
          degraded_reason: "rate_limited",
          missing_or_wrong_points: [
            "当前处于离线结构预检模式（未启用 AI 语义验真），仅做表达完整度预检，不会触发 FSRS-6 掌握度晋升。",
          ],
        }),
      )
      .mockResolvedValueOnce(
        makeResponse({
          score: 90,
          tier: "promoted",
          scoring_mode: "llm_rubric",
          promoted: true,
          missing_or_wrong_points: [],
        }),
      );

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({ conceptTitle: "限流降级重试测试" });
    });

    const draftText = "闭区间连续、开区间可导，则必存在中值点。";
    const textarea = (await screen.findByTestId(
      "feynman-explanation-textarea",
    )) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: draftText } });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("feynman-promotion-status")).toHaveTextContent(
        "feynmanRubric.degradedRateLimitDesc",
      );
    });
    expect(textarea.value).toBe(draftText);

    // Clicking dedicated Retry AI button preserves clean attempt state (no offline notice leaked into previous_missing_points)
    fireEvent.click(screen.getByTestId("feynman-degraded-retry-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("feynman-score-value")).toHaveTextContent("90");
    });
    expect(mockEvaluate).toHaveBeenLastCalledWith(
      expect.objectContaining({
        attempt_number: 1,
        previous_explanation: "",
        previous_missing_points: [],
      }),
      undefined,
      expect.any(AbortSignal),
    );
  });

  it("prevents double-click attempt inflation in patch retry and renders >=80 unpersisted state honestly with warning ring & retry sync", async () => {
    const onPromoted = vi.fn();
    mockEvaluate
      .mockResolvedValueOnce(
        makeResponse({
          score: 68,
          tier: "patch",
          promoted: false,
        }),
      )
      .mockResolvedValueOnce(
        makeResponse({
          score: 86,
          tier: "promoted",
          scoring_mode: "llm_rubric",
          promoted: false,
          promotion: {
            promoted: false,
            eligible: true,
            target: "none",
            scheduler_engine: "fsrs-6",
            reason: "promotion_write_failed",
            next_due_at: null,
            stability_days: null,
            mastery_level: null,
          },
        }),
      )
      .mockResolvedValueOnce(
        makeResponse({
          score: 86,
          tier: "promoted",
          scoring_mode: "llm_rubric",
          promoted: true,
          promotion: {
            promoted: true,
            eligible: true,
            target: "mastery_path",
            scheduler_engine: "fsrs-6",
            reason: "promoted_fsrs6",
            next_due_at: 1900000000,
            stability_days: 3.1,
            mastery_level: 1.0,
          },
        }),
      );

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "复测幂等与待同步测试",
        onPromoted,
      });
    });

    fireEvent.change(await screen.findByTestId("feynman-explanation-textarea"), {
      target: { value: "初始草稿。" },
    });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("feynman-score-value")).toHaveTextContent("68");
    });

    // Double-click patch retry button -> must stay at Attempt #2, NOT jump to #3
    fireEvent.click(screen.getByTestId("feynman-patch-retry-btn"));
    fireEvent.click(screen.getByTestId("feynman-patch-retry-btn"));
    expect(screen.getByTestId("feynman-attempt-badge")).toHaveTextContent(
      "feynmanRubric.attemptBadge:2",
    );

    fireEvent.click(screen.getByTestId("feynman-submit-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("feynman-score-value")).toHaveTextContent("86");
    });
    // Must NOT falsely say "score below 80" or paint green promoted ring when write failed
    expect(screen.getByTestId("feynman-tier-badge")).toHaveTextContent(
      "feynmanRubric.tierPassedNotPersisted",
    );
    expect(screen.getByTestId("feynman-promotion-status")).toHaveTextContent(
      "feynmanRubric.promotionWritePendingDesc",
    );
    expect(screen.getByTestId("feynman-score-ring")).toHaveAttribute(
      "data-tier",
      "patch",
    );
    expect(screen.getByTestId("feynman-score-ring-arc")).toHaveAttribute(
      "stroke",
      "var(--warning)",
    );
    expect(onPromoted).not.toHaveBeenCalled();

    // Footer exposes dedicated Retry mastery sync button -> clicking re-syncs and flips ring green
    fireEvent.click(screen.getByTestId("feynman-retry-sync-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("feynman-score-ring")).toHaveAttribute(
        "data-tier",
        "promoted",
      );
    });
    expect(screen.getByTestId("feynman-score-ring-arc")).toHaveAttribute(
      "stroke",
      "var(--success)",
    );
    expect(
      screen.queryByTestId("feynman-retry-sync-btn"),
    ).not.toBeInTheDocument();
    expect(onPromoted).toHaveBeenCalledTimes(1);
  });

  it("ignores stale in-flight evaluation response after switching concepts and stops active recording when disabled", async () => {
    let resolveFirst!: (val: FeynmanRubricResponse) => void;
    mockEvaluate.mockImplementationOnce(
      () =>
        new Promise<FeynmanRubricResponse>((resolve) => {
          resolveFirst = resolve;
        }),
    );

    const onPromotedFirst = vi.fn();
    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "概念 A",
        kcId: "kc-a",
        onPromoted: onPromotedFirst,
      });
    });

    fireEvent.change(await screen.findByTestId("feynman-explanation-textarea"), {
      target: { value: "概念 A 的回答" },
    });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));

    // Switch to Concept B while Concept A is still in flight
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "概念 B",
        kcId: "kc-b",
      });
    });
    await waitFor(() => {
      expect(screen.getByTestId("feynman-concept-title")).toHaveTextContent(
        "概念 B",
      );
    });

    // Late resolution for Concept A must be completely ignored
    await act(async () => {
      resolveFirst(makeResponse({ score: 95, tier: "promoted", promoted: true }));
    });
    expect(onPromotedFirst).not.toHaveBeenCalled();
    expect(screen.queryByTestId("feynman-result-section")).not.toBeInTheDocument();

    // Voice recorder stops active capture once when disabled flips true, without re-firing on fresh wrapper objects
    const mockStop = vi.fn();
    let elapsedTick = 4;
    mockVoiceRecorder.mockImplementation(() => ({
      state: "recording",
      error: null,
      errorCode: null,
      interimTranscript: "",
      elapsedSeconds: elapsedTick++,
      capabilities: { stt_configured: true },
      handleClick: vi.fn(),
      stop: mockStop,
    }));
    const { rerender } = render(
      <FeynmanVoiceInput onAppendTranscript={vi.fn()} disabled={false} />,
    );
    expect(mockStop).not.toHaveBeenCalled();
    rerender(<FeynmanVoiceInput onAppendTranscript={vi.fn()} disabled={true} />);
    expect(mockStop).toHaveBeenCalledTimes(1);
    // Re-render while disabled with a brand-new recorder object sharing the memoized stop callback
    rerender(<FeynmanVoiceInput onAppendTranscript={vi.fn()} disabled={true} />);
    expect(mockStop).toHaveBeenCalledTimes(1);
  });

  it("isolates drafts across different Mastery Paths that share the same local kcId (e.g. kp_1)", async () => {
    render(<FeynmanHost />);

    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "微积分：拉格朗日中值定理",
        entrySource: "mastery_kc",
        pathId: "path-calc",
        kcId: "kp_1",
        workspaceId: "ws-shared",
      });
    });
    const textarea1 = (await screen.findByTestId(
      "feynman-explanation-textarea",
    )) as HTMLTextAreaElement;
    fireEvent.change(textarea1, { target: { value: "微积分 kp_1 专属草稿" } });
    expect(textarea1.value).toBe("微积分 kp_1 专属草稿");

    // Switch to another Mastery Path with identical local kcId="kp_1" -> must NOT leak path-calc draft
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "线性代数：矩阵的秩",
        entrySource: "mastery_kc",
        pathId: "path-linalg",
        kcId: "kp_1",
        workspaceId: "ws-shared",
      });
    });
    await waitFor(() => {
      expect(screen.getByTestId("feynman-concept-title")).toHaveTextContent(
        "线性代数：矩阵的秩",
      );
    });
    const textarea2 = screen.getByTestId(
      "feynman-explanation-textarea",
    ) as HTMLTextAreaElement;
    expect(textarea2.value).toBe("");
    fireEvent.change(textarea2, { target: { value: "线代 kp_1 专属草稿" } });

    // Switch back to path-calc -> original draft is intact
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "微积分：拉格朗日中值定理",
        entrySource: "mastery_kc",
        pathId: "path-calc",
        kcId: "kp_1",
        workspaceId: "ws-shared",
      });
    });
    await waitFor(() => {
      expect(
        (screen.getByTestId("feynman-explanation-textarea") as HTMLTextAreaElement)
          .value,
      ).toBe("微积分 kp_1 专属草稿");
    });
  });

  it("remounts FeynmanVoiceInput on concept switch and locks retry buttons while submitting", async () => {
    const callbacks: Array<(txt: string) => void> = [];
    mockVoiceRecorder.mockImplementation((cb: (txt: string) => void) => {
      callbacks.push(cb);
      return {
        state: "idle",
        error: null,
        errorCode: null,
        interimTranscript: "",
        elapsedSeconds: 0,
        capabilities: { stt_configured: true },
        handleClick: vi.fn(),
      };
    });

    let resolveEval!: (val: FeynmanRubricResponse) => void;
    mockEvaluate
      .mockResolvedValueOnce(makeResponse({ score: 66, tier: "patch", promoted: false }))
      .mockImplementationOnce(
        () =>
          new Promise<FeynmanRubricResponse>((resolve) => {
            resolveEval = resolve;
          }),
      );

    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "概念甲",
        kcId: "kc-alpha",
        entrySource: "mastery_kc",
        pathId: "p-1",
      });
    });

    const textarea = (await screen.findByTestId(
      "feynman-explanation-textarea",
    )) as HTMLTextAreaElement;
    const callsBeforeSwitch = callbacks.length;
    expect(callsBeforeSwitch).toBeGreaterThanOrEqual(1);

    // Trigger an initial patch result, then submit again to keep submitting=true and verify patch button is disabled
    fireEvent.change(textarea, { target: { value: "概念甲草稿" } });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("feynman-patch-retry-btn")).not.toBeDisabled();
    });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));
    expect(screen.getByTestId("feynman-patch-retry-btn")).toBeDisabled();

    // Switch to Concept B -> FeynmanVoiceInput remounts with new key (aborting old recorder lifecycle)
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "概念乙",
        kcId: "kc-beta",
        entrySource: "mastery_kc",
        pathId: "p-1",
      });
    });
    await waitFor(() => {
      expect(screen.getByTestId("feynman-concept-title")).toHaveTextContent("概念乙");
    });
    expect(callbacks.length).toBeGreaterThan(callsBeforeSwitch);

    // Clean up dangling promise
    await act(async () => {
      resolveEval(makeResponse({ score: 90, tier: "promoted", promoted: true }));
    });
  });

  it("enforces client-side timeout in evaluateFeynmanRubric even when caller passes an AbortSignal", async () => {
    const actualClient = await vi.importActual<
      typeof import("@/features/feynman/feynman-client")
    >("@/features/feynman/feynman-client");
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((_url, init) => {
        return new Promise<Response>((_resolve, reject) => {
          const sig = init?.signal;
          if (sig?.aborted) {
            reject(sig.reason ?? new DOMException("Aborted", "AbortError"));
            return;
          }
          sig?.addEventListener(
            "abort",
            () => reject(sig.reason ?? new DOMException("Aborted", "AbortError")),
            { once: true },
          );
        });
      });

    try {
      const callerController = new AbortController();
      await expect(
        actualClient.evaluateFeynmanRubric(
          { concept_title: "超时测试", explanation: "挂起请求测试" },
          "ws-timeout",
          callerController.signal,
          30,
        ),
      ).rejects.toMatchObject({ name: "TimeoutError" });
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("strips reading-desk rw_* workspace ids from dt_workspace and payload scope so reading checkpoints never 404", async () => {
    const actualClient = await vi.importActual<
      typeof import("@/features/feynman/feynman-client")
    >("@/features/feynman/feynman-client");
    expect(actualClient.normalizeContentWorkspaceId("rw_8071cfdaf45d40b7a730db821c00db87")).toBeUndefined();
    expect(actualClient.normalizeContentWorkspaceId("*")).toBeUndefined();
    expect(actualClient.normalizeContentWorkspaceId("ws_real_123")).toBe("ws_real_123");

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(makeResponse({ score: 88, tier: "promoted", promoted: true })), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    try {
      await actualClient.evaluateFeynmanRubric(
        { concept_title: "拉格朗日中值定理", explanation: "闭连续开可导必存在切线平行割线" },
        "rw_8071cfdaf45d40b7a730db821c00db87",
      );
      const calledUrl = String(fetchSpy.mock.calls[0]?.[0] ?? "");
      expect(calledUrl).not.toContain("rw_8071cfdaf45d40b7a730db821c00db87");
      expect(calledUrl).toContain("dt_workspace=");
    } finally {
      fetchSpy.mockRestore();
    }

    mockEvaluate.mockResolvedValueOnce(makeResponse({ score: 90, tier: "promoted", promoted: true }));
    render(<FeynmanHost />);
    act(() => {
      dispatchOpenFeynmanRubric({
        conceptTitle: "阅读台费曼检查点",
        workspaceId: "rw_8071cfdaf45d40b7a730db821c00db87",
        entrySource: "reading_checkpoint",
      });
    });
    const textarea = (await screen.findByTestId("feynman-explanation-textarea")) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "闭区间连续、开区间可导时必存在中值点" } });
    fireEvent.click(screen.getByTestId("feynman-submit-btn"));
    await waitFor(() => {
      expect(mockEvaluate).toHaveBeenCalledTimes(1);
    });
    expect(mockEvaluate.mock.calls[0]?.[0]?.workspace_id).toBeNull();
    expect(mockEvaluate.mock.calls[0]?.[1]).toBeUndefined();
  });
});
