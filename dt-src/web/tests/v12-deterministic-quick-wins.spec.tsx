import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";
import {
  createKatexOptions,
  escapeLiteralPercents,
  katex,
  normalizeExtendedLatex,
} from "@/lib/katex-config";
import rehypeTaggedMath from "@/lib/rehype-tagged-math";
import { extractCodeVerification } from "@/features/chat/trace/code-verification";
import { CodeVerificationBadge } from "@/features/chat/trace/CodeVerificationBadge";
import {
  TurnPostActionBar,
  type TurnPedagogyActionPayload,
} from "@/features/chat/messages/TurnPostActionBar";
import {
  TodayReviewTab,
  type TodayReviewTabProps,
} from "@/features/review/components/TodayReviewTab";
import { FsrsMemoryBentoSection } from "@/features/review/components/FsrsMemoryBentoSection";
import type { StreamEvent } from "@/features/chat/model/protocol";

const fsrsBentoMocks = vi.hoisted(() => ({
  fetchPracticeFsrsBentoAnalytics: vi.fn(),
}));

vi.mock("@/features/review/transport/fsrs-bento-api", () => ({
  fetchPracticeFsrsBentoAnalytics: fsrsBentoMocks.fetchPracticeFsrsBentoAnalytics,
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="mock-md">{content}</div>,
}));

vi.mock("@/components/common/preload-rich-markdown", () => ({
  preloadRichMarkdownRenderer: vi.fn(() => Promise.resolve()),
}));

vi.mock("@/features/director/components/GuidedDailyDirectorCard", () => ({
  GuidedDailyDirectorCard: () => <div data-testid="mock-director" />,
}));

vi.mock("@/components/learning/AmbientAutopilotStrip", () => ({
  AmbientAutopilotStrip: () => <div data-testid="mock-autopilot" />,
}));

vi.mock("@/hooks/useSubjectFocusScope", () => ({
  useSubjectFocusScope: () => ({ isScoped: false, subjectId: "" }),
}));

const FORBIDDEN_STUDENT_JARGON = /\b(?:FSRS(?:-\d+)?|BKT|KST|Log-Loss)\b|\/api\//i;

function makeEvent(
  partial: Partial<StreamEvent> & Pick<StreamEvent, "type">,
): StreamEvent {
  return {
    content: "",
    source: "chat",
    stage: "",
    timestamp: 1_734_000_000,
    metadata: {},
    ...partial,
  };
}

function makeTodayTabProps(
  overrides: Partial<TodayReviewTabProps> = {},
): TodayReviewTabProps {
  return {
    scope: "*",
    workspaces: [],
    summary: {
      total: 24,
      due: 8,
      overdue: 0,
      mistakes: 2,
      next_due_at: null,
      day_end: 1_734_220_799,
      timezone: "Asia/Shanghai",
      reviewed_today: 4,
      daily_budget: 20,
      new_available: 5,
      unseen_bank_total: 10,
      new_cards_per_day: 15,
    },
    unifiedQueue: null,
    stagedInbox: null,
    visibleStagedItems: [],
    visibleAutoEnqueuedItems: [],
    stagedBusy: null,
    reminderPrefs: null,
    reminderTimeDraft: "20:00",
    setReminderTimeDraft: vi.fn(),
    reminderOpen: false,
    setReminderOpen: vi.fn(),
    reminderBusy: false,
    onSaveReminder: vi.fn(),
    onSyncReminderCalendar: vi.fn(),
    targetOpen: false,
    onToggleTarget: vi.fn(),
    examDateDraft: "",
    setExamDateDraft: vi.fn(),
    budgetDraft: 20,
    setBudgetDraft: vi.fn(),
    newPerDayDraft: 15,
    setNewPerDayDraft: vi.fn(),
    savingTarget: false,
    boostingNew: false,
    onSaveStudyTarget: vi.fn(),
    onBoostExtraNew: vi.fn(),
    onDecideStaged: vi.fn(),
    onBatchStaged: vi.fn(),
    onUndoAutoEnqueued: vi.fn(),
    onChangeWorkspaceScope: vi.fn(),
    onStart: vi.fn(),
    onStartIds: vi.fn(),
    onOpenImport: vi.fn(),
    onRefresh: vi.fn(),
    onSetNotice: vi.fn(),
    starting: false,
    revision: 0,
    isFocusedStudySurface: false,
    isResearchStudioSurface: false,
    hasNarrowTaxonomyScope: false,
    practiceMode: "interleaved",
    onChangePracticeMode: vi.fn(),
    ...overrides,
  };
}

describe("v1.2 Deterministic Quick Wins", () => {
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

  describe("1. KaTeX literal percent escaping hardening", () => {
    it("escapes space-preceded, CJK-preceded, punctuation-preceded, and post-linebreak percents while staying idempotent", () => {
      expect(escapeLiteralPercents(String.raw`P(D \mid +) = 16.42 % \approx \frac{1}{6}`)).toBe(
        String.raw`P(D \mid +) = 16.42 \% \approx \frac{1}{6}`,
      );
      expect(escapeLiteralPercents(String.raw`\text{灵敏度 99% 与概率%}`)).toBe(
        String.raw`\text{灵敏度 99\% 与概率\%}`,
      );
      expect(escapeLiteralPercents(String.raw`\text{大约 16.42 % 左右}`)).toBe(
        String.raw`\text{大约 16.42 \% 左右}`,
      );
      // Genuine space-preceded TeX comment (e.g. `x=1 % \tag{2}`) stays untouched!
      expect(escapeLiteralPercents(String.raw`x=1 % \tag{2}`)).toBe(
        String.raw`x=1 % \tag{2}`,
      );
      expect(escapeLiteralPercents(String.raw`50.% + [x]%`)).toBe(
        String.raw`50.\% + [x]\%`,
      );
      expect(escapeLiteralPercents(String.raw`a \\% b`)).toBe(
        String.raw`a \\\% b`,
      );
      // Already-escaped `\%` stays untouched (idempotent)
      expect(escapeLiteralPercents(String.raw`50\% + 25\%`)).toBe(
        String.raw`50\% + 25\%`,
      );
      // Single-line bare `%` does not swallow the expression
      expect(escapeLiteralPercents("%")).toBe(String.raw`\%`);
      // Multiline genuine TeX comments at line start remain untouched while inline percents escape
      const multiline = [
        String.raw`\begin{aligned}`,
        "  % Bayes posterior check 100%",
        String.raw`  P(D \mid +) &= 16.42 % \approx \frac{1}{6}`,
        String.raw`\end{aligned}`,
      ].join("\n");
      expect(escapeLiteralPercents(multiline)).toBe(
        [
          String.raw`\begin{aligned}`,
          "  % Bayes posterior check 100%",
          String.raw`  P(D \mid +) &= 16.42 \% \approx \frac{1}{6}`,
          String.raw`\end{aligned}`,
        ].join("\n"),
      );
    });

    it("renders hardened percent formulas with real KaTeX throwOnError=true without silently truncating trailing math", () => {
      const cases = [
        String.raw`P(D \mid +) = 16.42 % \approx \frac{1}{6}`,
        String.raw`\text{灵敏度 99% 与概率%}`,
        String.raw`\frac{98 %}{99 %}`,
        String.raw`\begin{aligned} x &= 16.42 % \\% y &= 50 % \end{aligned}`,
      ];
      for (const raw of cases) {
        const normalized = normalizeExtendedLatex(raw);
        const html = katex.renderToString(
          normalized,
          createKatexOptions({ throwOnError: true }),
        );
        expect(html).toContain("%");
      }
      const bayesHtml = katex.renderToString(
        normalizeExtendedLatex(String.raw`P(D \mid +) = 16.42 % \approx \frac{1}{6}`),
        createKatexOptions({ throwOnError: true }),
      );
      expect(bayesHtml).toContain("16.42");
      expect(bayesHtml).toContain("≈");
    });

    it("triggers normalization inside rehypeTaggedMath for space-preceded and CJK-preceded percents", () => {
      const transform = rehypeTaggedMath();
      const tree = {
        type: "root",
        children: [
          {
            type: "element",
            tagName: "code",
            properties: { className: ["language-math", "math-inline"] },
            children: [{ type: "text", value: String.raw`16.42 % \approx 1/6` }],
          },
          {
            type: "element",
            tagName: "code",
            properties: { className: ["language-math", "math-display"] },
            children: [{ type: "text", value: String.raw`\text{概率%}` }],
          },
        ],
      };
      transform(tree);
      expect(tree.children[0].children[0].value).toBe(String.raw`16.42 \% \approx 1/6`);
      expect(tree.children[1].children[0].value).toBe(String.raw`\text{概率\%}`);
    });
  });

  describe("2. Deterministic code & symbolic verification trust badge", () => {
    it("extracts verified runs strictly and rejects shell, failed, timed-out, or trailing-failure runs", () => {
      // Shell exec is never treated as math/code calculation verification
      expect(
        extractCodeVerification([
          makeEvent({
            type: "tool_call",
            content: "exec",
            metadata: { call_id: "c1", args: { language: "shell", code: "ls -la" } },
          }),
          makeEvent({
            type: "tool_result",
            content: "README.md",
            metadata: { call_id: "c1", tool: "exec", tool_metadata: { exit_code: 0 } },
          }),
        ]),
      ).toBeNull();

      // Failed exit code or timeout returns null
      expect(
        extractCodeVerification([
          makeEvent({
            type: "tool_call",
            content: "exec",
            metadata: { call_id: "c2", args: { language: "python", code: "1/0" } },
          }),
          makeEvent({
            type: "tool_result",
            content: "ZeroDivisionError",
            metadata: { call_id: "c2", tool: "exec", tool_metadata: { exit_code: 1 } },
          }),
        ]),
      ).toBeNull();

      expect(
        extractCodeVerification([
          makeEvent({
            type: "tool_call",
            content: "exec",
            metadata: { call_id: "c3", args: { language: "python", code: "while True: pass" } },
          }),
          makeEvent({
            type: "tool_result",
            content: "",
            metadata: {
              call_id: "c3",
              tool: "exec",
              tool_metadata: { exit_code: 0, timed_out: true },
            },
          }),
        ]),
      ).toBeNull();

      // Trailing failure invalidates earlier success
      expect(
        extractCodeVerification([
          makeEvent({
            type: "tool_call",
            content: "exec",
            metadata: { call_id: "ok1", args: { code: "print(2+2)" } },
          }),
          makeEvent({
            type: "tool_result",
            content: "4",
            metadata: { call_id: "ok1", tool: "exec", tool_metadata: { exit_code: 0 } },
          }),
          makeEvent({
            type: "tool_call",
            content: "exec",
            metadata: { call_id: "bad2", args: { code: "assert False" } },
          }),
          makeEvent({
            type: "tool_result",
            content: "AssertionError",
            metadata: { call_id: "bad2", tool: "exec", tool_metadata: { exit_code: 1 } },
          }),
        ]),
      ).toBeNull();

      // Orphan exec tool_result without paired tool_call (e.g. shell call evicted by preview compaction) must NOT false-positive
      expect(
        extractCodeVerification([
          makeEvent({
            type: "tool_result",
            content: "README.md\n\nExit code: 0",
            metadata: { tool: "exec", tool_metadata: { exit_code: 0 } },
          }),
        ]),
      ).toBeNull();

      // Raw sandbox/spec.py failure formats without exit_code metadata are rejected
      for (const failedOutput of [
        "Error: sandbox unavailable",
        "partial output\n(command timed out)",
        "AssertionError\nExit code: 2",
      ]) {
        expect(
          extractCodeVerification([
            makeEvent({
              type: "tool_call",
              content: "exec",
              metadata: { call_id: "raw-fail", args: { language: "python", code: "assert False" } },
            }),
            makeEvent({
              type: "tool_result",
              content: failedOutput,
              metadata: { call_id: "raw-fail", tool: "exec" },
            }),
          ]),
        ).toBeNull();
      }

      // Self-healing retry (fail -> pass) surfaces only the verified run & strips both Exit code: 0 and artifact boilerplate
      const healed = extractCodeVerification([
        makeEvent({
          type: "tool_call",
          content: "exec",
          metadata: { call_id: "r1", args: { code: "print(x)" } },
        }),
        makeEvent({
          type: "tool_result",
          content: "NameError: name 'x' is not defined",
          metadata: { call_id: "r1", tool: "exec", tool_metadata: { exit_code: 1 } },
        }),
        makeEvent({
          type: "tool_call",
          content: "exec",
          metadata: {
            call_id: "r2",
            args: {
              language: "python",
              code: "import sympy as sp\nx = sp.Symbol('x')\nprint(sp.integrate(x**2, (x, 0, 1)))",
            },
          },
        }),
        makeEvent({
          type: "tool_result",
          content: "1/3\n\nExit code: 0\n\nNo new or changed artifacts were produced by this call.",
          metadata: {
            call_id: "r2",
            tool: "exec",
            tool_metadata: { exit_code: 0, timed_out: false, sandbox_error: "" },
          },
        }),
      ]);
      expect(healed).not.toBeNull();
      expect(healed?.verifiedCount).toBe(1);
      expect(healed?.usesSymbolic).toBe(true);
      expect(healed?.runs[0].output).toBe("1/3");
    });

    it("renders an expandable warm-paper trust badge after streaming completes in both ZH and EN", async () => {
      const events: StreamEvent[] = [
        makeEvent({
          type: "tool_call",
          content: "exec",
          metadata: {
            call_id: "sym1",
            args: {
              language: "python",
              code: "import sympy as sp\nprint(sp.Rational(99, 603))",
            },
          },
        }),
        makeEvent({
          type: "tool_result",
          content: "11/67",
          metadata: {
            call_id: "sym1",
            tool: "exec",
            tool_metadata: { exit_code: 0, timed_out: false, sandbox_error: "" },
          },
        }),
      ];

      // Hidden while streaming
      const { rerender } = render(<CodeVerificationBadge events={events} isStreaming />);
      expect(screen.queryByTestId("code-verification-badge")).toBeNull();

      // Visible once settled
      rerender(<CodeVerificationBadge events={events} isStreaming={false} />);
      const badge = screen.getByTestId("code-verification-badge");
      expect(badge).toHaveTextContent("SymPy 验算 · 已通过");
      expect(badge).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByTestId("code-verification-details")).toBeNull();

      fireEvent.click(badge);
      expect(badge).toHaveAttribute("aria-expanded", "true");
      const details = screen.getByTestId("code-verification-details");
      expect(details).toHaveTextContent("sp.Rational(99, 603)");
      expect(details).toHaveTextContent("11/67");
      expect(details.textContent).not.toMatch(FORBIDDEN_STUDENT_JARGON);

      // Switch to EN on a clean mount
      cleanup();
      const i18nInstance = initI18n("en");
      await ensureLanguage("en");
      await i18nInstance.changeLanguage("en");
      render(<CodeVerificationBadge events={events} isStreaming={false} />);
      expect(screen.getByTestId("code-verification-badge")).toHaveTextContent(
        "Verify with SymPy · Verified",
      );
    });
  });

  describe("3. Low-noise adaptive follow-up capsules in TurnPostActionBar", () => {
    const CONCISE_SUBSTANTIVE_ZH =
      "贝叶斯定理的本质是用新证据更新先验判断：先看基础患病率，再看检测的真阳性与假阳性比例，就能算出后验概率。"; // 52..90 chars check below

    it("renders exact 3 adaptive capsules on concise replies (60..119 chars) without showing 4-chip refinement bar", async () => {
      const answer = `${CONCISE_SUBSTANTIVE_ZH}因此低概率事件即使检测准确度很高，假阳性仍可能占大头。`;
      expect(answer.length).toBeGreaterThanOrEqual(60);
      expect(answer.length).toBeLessThan(120);

      const onPedagogyAction = vi.fn<(payload: TurnPedagogyActionPayload) => void>();
      render(
        <TurnPostActionBar
          userPrompt="直觉上怎么理解贝叶斯定理？"
          assistantAnswer={answer}
          isLastAssistant
          turnPedagogyMeta={{ stage: "direct", pace_delta: 0 }}
          onPedagogyAction={onPedagogyAction}
        />,
      );

      expect(screen.queryByTestId("explanation-refinement-bar")).toBeNull();
      const capsuleBar = screen.getByTestId("adaptive-followup-capsules");
      expect(capsuleBar.querySelectorAll("button")).toHaveLength(3);
      expect(screen.getByTestId("adaptive-capsule-simpler")).toHaveTextContent("讲通俗一点");
      expect(screen.getByTestId("adaptive-capsule-deeper")).toHaveTextContent("深入推导一步");
      expect(screen.getByTestId("adaptive-capsule-analogy")).toHaveTextContent("换个类比");

      fireEvent.click(screen.getByTestId("adaptive-capsule-simpler"));
      expect(onPedagogyAction).toHaveBeenLastCalledWith(
        expect.objectContaining({
          pedagogyTurn: { pace_delta_step: -1 },
        }),
      );

      fireEvent.click(screen.getByTestId("adaptive-capsule-deeper"));
      expect(onPedagogyAction).toHaveBeenLastCalledWith(
        expect.objectContaining({
          prompt: expect.any(String),
          pedagogyTurn: {},
        }),
      );

      fireEvent.click(screen.getByTestId("adaptive-capsule-analogy"));
      expect(onPedagogyAction).toHaveBeenLastCalledWith(
        expect.objectContaining({
          pedagogyTurn: expect.objectContaining({
            cognitive_lens: "analogy",
            explanation_move: "plain_analogy",
          }),
        }),
      );

      // EN bilingual copy via i18n catalog
      cleanup();
      const i18nInstance = initI18n("en");
      await ensureLanguage("en");
      await i18nInstance.changeLanguage("en");
      render(
        <TurnPostActionBar
          userPrompt="Explain Bayes theorem intuitively"
          assistantAnswer={answer}
          language="en"
          isLastAssistant
          turnPedagogyMeta={{ stage: "direct", pace_delta: 0 }}
          onPedagogyAction={onPedagogyAction}
        />,
      );
      expect(screen.getByTestId("adaptive-capsule-simpler")).toHaveTextContent("Explain more simply");
      expect(screen.getByTestId("adaptive-capsule-deeper")).toHaveTextContent("Go deeper");
      expect(screen.getByTestId("adaptive-capsule-analogy")).toHaveTextContent("Try another analogy");
    });

    it("adds Go deeper capsule to live pace controls on >=120-char turns and suppresses adaptive capsules on C4 exclusive modes", () => {
      const longAnswer = `${CONCISE_SUBSTANTIVE_ZH}因此低概率事件即使检测准确度很高，假阳性仍可能占大头。`.repeat(2);
      const onPedagogyAction = vi.fn();

      const { rerender } = render(
        <TurnPostActionBar
          userPrompt="讲一下贝叶斯定理"
          assistantAnswer={longAnswer}
          isLastAssistant
          turnPedagogyMeta={{ stage: "direct", pace_delta: 0 }}
          onPedagogyAction={onPedagogyAction}
        />,
      );

      // >=120 chars shows live Go deeper inside wrapping guided-followup-bar and avoids duplicating adaptive-followup-capsules
      expect(screen.queryByTestId("adaptive-followup-capsules")).toBeNull();
      expect(screen.getByTestId("guided-followup-bar").className).toContain("flex-wrap");
      const deeperBtn = screen.getByTestId("followup-go-deeper-btn");
      expect(deeperBtn).toBeInTheDocument();
      fireEvent.click(deeperBtn);
      expect(onPedagogyAction).toHaveBeenCalledTimes(1);

      // Suppressed on feynman_invite and one_bite_has_more
      rerender(
        <TurnPostActionBar
          userPrompt="讲一下贝叶斯定理"
          assistantAnswer={`${CONCISE_SUBSTANTIVE_ZH}因此低概率事件假阳性仍占大头。`}
          isLastAssistant
          turnPedagogyMeta={{ stage: "feynman_invite" }}
          onPedagogyAction={onPedagogyAction}
        />,
      );
      expect(screen.queryByTestId("adaptive-followup-capsules")).toBeNull();

      rerender(
        <TurnPostActionBar
          userPrompt="讲一下贝叶斯定理"
          assistantAnswer={`${CONCISE_SUBSTANTIVE_ZH}因此低概率事件假阳性仍占大头。`}
          isLastAssistant
          turnPedagogyMeta={{ stage: "one_bite_step", one_bite_has_more: true }}
          onPedagogyAction={onPedagogyAction}
        />,
      );
      expect(screen.queryByTestId("adaptive-followup-capsules")).toBeNull();
    });
  });

  describe("4. Jargon-free native Anki .apkg export direct entry on Review surfaces", () => {
    it("surfaces free native Anki .apkg export button on TodayReviewTab without raw algorithm jargon", () => {
      const onOpenExport = vi.fn();
      render(<TodayReviewTab {...makeTodayTabProps({ onOpenExport })} />);

      const exportBtn = screen.getByTestId("today-free-apkg-export-btn");
      expect(exportBtn).toBeInTheDocument();
      expect(exportBtn.textContent).toContain(".apkg");
      expect(exportBtn.textContent).not.toMatch(FORBIDDEN_STUDENT_JARGON);

      fireEvent.click(exportBtn);
      expect(onOpenExport).toHaveBeenCalledTimes(1);
    });

    it("surfaces zero-lock-in Anki .apkg portability strip on FsrsMemoryBentoSection in both empty and populated states", async () => {
      fsrsBentoMocks.fetchPracticeFsrsBentoAnalytics.mockResolvedValueOnce({
        total_active_cards: 0,
        active_days_180d: 0,
        current_streak_days: 0,
        target_retention_pct: 85,
        peak_hour: null,
        heatmap_180d: [],
        weekly_rhythm_7d: [],
        forecast_30d: [],
        maturity_buckets: [],
        retention_12w: [],
        hourly_accuracy_24h: [],
      });

      const onOpenExport = vi.fn();
      render(<FsrsMemoryBentoSection onOpenExport={onOpenExport} />);

      const strip = await screen.findByTestId("memory-bento-apkg-strip");
      expect(strip).toBeInTheDocument();
      expect(strip.textContent).toContain(".apkg");
      expect(strip.textContent).not.toMatch(FORBIDDEN_STUDENT_JARGON);

      fireEvent.click(screen.getByTestId("memory-bento-apkg-export-btn"));
      expect(onOpenExport).toHaveBeenCalledTimes(1);

      cleanup();

      fsrsBentoMocks.fetchPracticeFsrsBentoAnalytics.mockResolvedValueOnce({
        total_active_cards: 18,
        active_days_180d: 12,
        current_streak_days: 5,
        target_retention_pct: 88,
        peak_hour: 21,
        heatmap_180d: [{ date: "2026-12-13", review_count: 6, level: 2 }],
        weekly_rhythm_7d: [{ date: "2026-12-13", review_count: 6 }],
        forecast_30d: [{ date: "2026-12-14", total_count: 4, mature_count: 2, consolidating_count: 2 }],
        maturity_buckets: [{ tier: "mature", count: 10, share_pct: 56 }],
        retention_12w: [{ week_start: "2026-12-07", samples: 12, hits: 11, retention_pct: 91.7 }],
        hourly_accuracy_24h: [{ hour: 21, samples: 8, hits: 7, accuracy_pct: 87.5 }],
      });

      const onOpenExportPopulated = vi.fn();
      render(<FsrsMemoryBentoSection onOpenExport={onOpenExportPopulated} />);

      await waitFor(() => {
        expect(screen.getByTestId("memory-bento-section")).toBeInTheDocument();
      });
      const populatedStrip = screen.getByTestId("memory-bento-apkg-strip");
      expect(populatedStrip.textContent).not.toMatch(FORBIDDEN_STUDENT_JARGON);
      fireEvent.click(screen.getByTestId("memory-bento-apkg-export-btn"));
      expect(onOpenExportPopulated).toHaveBeenCalledTimes(1);
    });
  });
});
