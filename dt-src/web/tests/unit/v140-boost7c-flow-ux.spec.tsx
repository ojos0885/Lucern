import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  GentleBacklogRecoveryBanner,
  shouldSuggestGentleRecovery,
} from "@/components/learning/practice/GentleBacklogRecoveryBanner";
import {
  FsrsAdvancedSchedulingPanel,
  clampSafeIntervalDays,
} from "@/components/learning/practice/insights/FsrsAdvancedSchedulingPanel";
import { ImageOcclusionReviewCard } from "@/components/learning/practice/ImageOcclusionReviewCard";
import { AnnotationLayer } from "@/components/reading/AnnotationLayer";
import {
  InlineScratchpadDrawer,
  SCRATCHPAD_STORAGE_PREFIX,
} from "@/components/learning/practice/session/InlineScratchpadDrawer";
import { ReviewRatings } from "@/components/learning/practice/session/ReviewRatings";
import { TokenSavingsTrustPill } from "@/shared/ui/TokenSavingsTrustPill";
import { LetterpressStudyReceiptCard } from "@/features/review/components/LetterpressStudyReceiptCard";
import * as practiceApi from "@/lib/practice-api";
import type { AnnotationItem } from "@/lib/reading-api";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh", resolvedLanguage: "zh" },
  }),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...props
  }: {
    href: string;
    children: React.ReactNode;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

describe("Lucern v1.4.0 Boost #7C — Study Flow, Stationery Tactility & Trust UX", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it("1. GentleBacklogRecoveryBanner triggers warmly on >=3d gap or >40 overdue with 1-click toggle and zero scary red", async () => {
    expect(shouldSuggestGentleRecovery({ overdueCount: 40, daysSinceLastReview: 2 })).toBe(false);
    expect(shouldSuggestGentleRecovery({ overdueCount: 10, daysSinceLastReview: 3 })).toBe(true);
    expect(shouldSuggestGentleRecovery({ overdueCount: 41, daysSinceLastReview: 0 })).toBe(true);

    // Below threshold renders nothing
    const { rerender } = render(
      <GentleBacklogRecoveryBanner overdueCount={20} daysSinceLastReview={1} />,
    );
    expect(screen.queryByTestId("gentle-backlog-recovery-banner")).toBeNull();

    // Above threshold renders warm-paper single banner with 15-card gentle copy
    const onToggle = vi.fn();
    const onDismiss = vi.fn();
    rerender(
      <GentleBacklogRecoveryBanner
        overdueCount={58}
        daysSinceLastReview={4}
        dailyCap={15}
        spreadDays={5}
        onToggleRecovery={onToggle}
        onDismiss={onDismiss}
      />,
    );

    const banner = screen.getByTestId("gentle-backlog-recovery-banner");
    expect(banner).toHaveAttribute("data-banner-budget", "single");
    expect(banner).toHaveAttribute("data-tone", "warm-gentle");
    expect(banner.textContent).toContain("欢迎回来");
    expect(banner.textContent).toContain("15");
    expect(banner.textContent).not.toMatch(/\bFSRS\b/);
    expect(banner.className).not.toMatch(/\b(?:bg-red|text-red|border-red|destructive)\b/);

    // 1-click enable & disable
    const toggleBtn = screen.getByTestId("gentle-recovery-toggle-btn");
    expect(toggleBtn).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(toggleBtn);
    await waitFor(() => expect(onToggle).toHaveBeenCalledWith(true));
    expect(toggleBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("gentle-recovery-active-pill")).toBeVisible();

    fireEvent.click(toggleBtn);
    await waitFor(() => expect(onToggle).toHaveBeenCalledWith(false));
    expect(toggleBtn).toHaveAttribute("aria-pressed", "false");

    // Dismiss hides banner cleanly
    fireEvent.click(screen.getByTestId("gentle-recovery-dismiss-btn"));
    expect(onDismiss).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("gentle-backlog-recovery-banner")).toBeNull();
  });

  it("2. FsrsAdvancedSchedulingPanel adds pre-exam pause new cards, gentle recovery, and slip-clamped interval nudge", async () => {
    expect(clampSafeIntervalDays(-5, 10)).toMatchObject({
      appliedDays: 1,
      clamped: true,
      clampReason: "below_safe_min",
    });
    expect(clampSafeIntervalDays(999, 10)).toMatchObject({
      appliedDays: 30,
      clamped: true,
      clampReason: "above_safe_max",
    });

    vi.spyOn(practiceApi, "getPracticeStudyTarget").mockResolvedValue({
      desired_retention: 0.9,
      new_cards_per_day: 15,
    } as Awaited<ReturnType<typeof practiceApi.getPracticeStudyTarget>>);
    const updateSpy = vi
      .spyOn(practiceApi, "updatePracticeStudyTarget")
      .mockResolvedValue({} as Awaited<ReturnType<typeof practiceApi.updatePracticeStudyTarget>>);
    const onRecovery = vi.fn();
    const onNudge = vi.fn();

    render(
      <FsrsAdvancedSchedulingPanel
        profile={null}
        workspaceId="ws_7c"
        overdueCount={48}
        daysSinceLastReview={4}
        activeCardId={77}
        activeCardIntervalDays={10}
        activeCardStability={11.2}
        activeCardDifficulty={4.8}
        onApplyGentleRecovery={onRecovery}
        onNudgeCardInterval={onNudge}
      />,
    );

    const drawer = screen.getByTestId("fsrs-advanced-scheduling-drawer") as HTMLDetailsElement;
    drawer.open = true;
    fireEvent(drawer, new Event("toggle"));

    // Pause new cards -> new_cards_per_day: 0
    const pauseBtn = await screen.findByTestId("fsrs-pause-new-cards-toggle-btn");
    fireEvent.click(pauseBtn);
    await waitFor(() =>
      expect(updateSpy).toHaveBeenCalledWith({ new_cards_per_day: 0 }, "ws_7c"),
    );

    // Gentle backlog recovery toggle
    fireEvent.click(screen.getByTestId("fsrs-gentle-recovery-toggle-btn"));
    await waitFor(() =>
      expect(onRecovery).toHaveBeenCalledWith({ dailyCap: 15, spreadDays: 5, active: true }),
    );

    // Slip-proof single-card interval nudge (999 -> safely clamped to 30)
    const nudgeInput = screen.getByTestId("fsrs-interval-nudge-input");
    fireEvent.change(nudgeInput, { target: { value: "999" } });
    expect(screen.getByTestId("fsrs-interval-nudge-clamp-notice")).toBeVisible();
    fireEvent.click(screen.getByTestId("fsrs-interval-nudge-apply-btn"));
    await waitFor(() =>
      expect(onNudge).toHaveBeenCalledWith(
        expect.objectContaining({
          cardId: 77,
          requestedDays: 999,
          appliedDays: 30,
          clamped: true,
        }),
      ),
    );
    // Zero internal FSRS acronym leakage in learner-facing UI copy
    expect(drawer.textContent).not.toMatch(/\bFSRS\b/);
  });

  it("3. ImageOcclusionReviewCard renders polka-dot washi tape, toggles all masks on Alt+T, and ignores Alt+T while typing in inputs", () => {
    const occlusion = {
      image_data_url: "data:image/png;base64,AAA",
      boxes: [
        { id: "m1", x0: 0.1, y0: 0.1, x1: 0.35, y1: 0.3, label: "Mitosis" },
        { id: "m2", x0: 0.5, y0: 0.4, x1: 0.8, y1: 0.65, label: "Meiosis" },
      ],
      active_box_id: "m1",
      mode: "hide_all_guess_one" as const,
    };

    render(
      <div>
        <input data-testid="unrelated-text-input" type="text" />
        <textarea data-testid="unrelated-textarea" />
        <ImageOcclusionReviewCard occlusion={occlusion} revealed={false} />
      </div>,
    );

    const card = screen.getByTestId("image-occlusion-review-card");
    const m1 = screen.getByTestId("occlusion-mask-m1");
    const m2 = screen.getByTestId("occlusion-mask-m2");

    // Washi-tape polka-dot visual texture + forgiving click target classes
    expect(m1).toHaveAttribute("data-washi-tape", "target");
    expect(m2).toHaveAttribute("data-washi-tape", "context");
    expect(m1.style.backgroundImage).toContain("radial-gradient");
    expect(m1.className).toContain("min-h-7");
    expect(m1.className).toContain("min-w-7");
    expect(card).toHaveAttribute("data-occlusion-revealed", "false");

    // Input focus exemption: Alt+T while focused in <input> MUST be ignored
    const input = screen.getByTestId("unrelated-text-input");
    input.focus();
    fireEvent.keyDown(input, { key: "t", code: "KeyT", altKey: true });
    expect(card).toHaveAttribute("data-occlusion-revealed", "false");
    expect(m1).toHaveAttribute("data-uncovered", "false");

    // Input focus exemption: Alt+T while focused in <textarea> MUST be ignored
    const textarea = screen.getByTestId("unrelated-textarea");
    textarea.focus();
    fireEvent.keyDown(textarea, { key: "T", code: "KeyT", altKey: true });
    expect(card).toHaveAttribute("data-occlusion-revealed", "false");

    // Blur input -> global Alt+T reveals ALL masks immediately
    textarea.blur();
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true });
    expect(card).toHaveAttribute("data-occlusion-revealed", "true");
    expect(m1).toHaveAttribute("data-uncovered", "true");
    expect(m2).toHaveAttribute("data-uncovered", "true");
    expect(m1).toHaveAttribute("data-washi-tape", "uncovered");

    // Press Alt+T again -> hides ALL masks cleanly
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true });
    expect(card).toHaveAttribute("data-occlusion-revealed", "false");
    expect(m1).toHaveAttribute("data-uncovered", "false");
    expect(m2).toHaveAttribute("data-uncovered", "false");
  });

  it("4. AnnotationLayer enforces mix-blend-multiply on warm paper themes and switches to gentle low-opacity blend in night theme", () => {
    const sampleAnnotations: AnnotationItem[] = [
      {
        annotation_id: "ann-hl-1",
        locator: 1,
        kind: "highlight",
        color: "yellow",
        quote: "Fundamental Theorem of Calculus",
        note: "",
        author: "user",
        source_anchor: "p.1",
        rects: [[0.1, 0.2, 0.7, 0.25]],
        created_at: 1700000000,
        updated_at: 1700000000,
      },
    ];

    const { container, rerender } = render(
      <AnnotationLayer annotations={sampleAnnotations} readerTheme="sepia" />,
    );
    const sepiaMark = container.querySelector<HTMLElement>('[data-highlight-blend="multiply"]');
    expect(sepiaMark).toBeTruthy();
    expect(sepiaMark?.className).toContain("mix-blend-multiply");

    // Auto theme also preserves mix-blend-multiply in light mode and dark white-paper PDFs,
    // switching to soft low-opacity mix-blend-screen only under adaptive dark-ink PDF mode
    rerender(<AnnotationLayer annotations={sampleAnnotations} readerTheme="auto" />);
    const autoMark = container.querySelector<HTMLElement>('[data-highlight-blend="multiply"]');
    expect(autoMark).toBeTruthy();
    expect(autoMark?.className).toContain("mix-blend-multiply");
    expect(autoMark?.className).toContain("[[data-pdf-ink=adaptive][data-theme-mode=dark]_&]:mix-blend-screen");
    expect(autoMark?.className).toContain("[[data-pdf-ink=adaptive][data-theme-mode=dark]_&]:opacity-60");
    expect(autoMark?.className).not.toContain("[[data-theme-mode=dark]_&]:mix-blend-screen");

    // Night theme switches cleanly to soft low-opacity mix-blend-screen over inverted dark PDF canvas
    rerender(
      <AnnotationLayer
        annotations={sampleAnnotations}
        readerTheme="night"
        flashRects={[[0.1, 0.3, 0.5, 0.35]]}
        flashColor="yellow"
      />,
    );
    const nightMark = container.querySelector<HTMLElement>('[data-highlight-blend="screen-soft"]');
    expect(nightMark).toBeTruthy();
    expect(nightMark?.className).toContain("mix-blend-screen");
    expect(nightMark?.className).not.toContain("mix-blend-multiply");
    expect(nightMark?.style.background).toContain("0.22");
    const nightFlash = container.querySelector<HTMLElement>("[data-dt-flash-mode]");
    expect(nightFlash?.className).toContain("mix-blend-screen");
    expect(nightFlash?.style.backgroundColor).toContain("0.24");
  });

  it("5. InlineScratchpadDrawer & ReviewRatings deliver 3-segment bar, ✓/✗ score slot, resizable drawer, and debounced sessionStorage auto-save with zero manual Save button", () => {
    vi.useFakeTimers();
    try {
      const onPrev = vi.fn();
      const onDefer = vi.fn();
      const onScratchpadChange = vi.fn();
      const rate = vi.fn().mockResolvedValue(undefined);
      const showReference = vi.fn().mockResolvedValue(undefined);

      render(
        <ReviewRatings
          answer="x = 2"
          busy={false}
          conflict={false}
          correct={true}
          pending={{ current: false }}
          question={{ entry: { id: 808 } } as never}
          rate={rate}
          reference={{ correct_answer: "x = 2", explanation: "" }}
          rubricGrade={null}
          showReference={showReference}
          submission={{ current: null }}
          t={
            ((k: string, opts?: Record<string, unknown>) =>
              typeof opts?.defaultValue === "string" ? opts.defaultValue : k) as unknown as Parameters<
              typeof ReviewRatings
            >[0]["t"]
          }
          transferVerdict={null}
          onPrevCard={onPrev}
          canGoPrev={true}
          onDeferCard={onDefer}
          sessionCorrectCount={6}
          sessionIncorrectCount={2}
          onScratchpadChange={onScratchpadChange}
        />,
      );

      // Minimalist 3-segment footer bar + lightweight ✓/✗ score slot
      expect(screen.getByTestId("review-minimal-bottom-bar")).toBeVisible();
      expect(screen.getByTestId("review-score-slot").textContent).toContain("✓ 6");
      expect(screen.getByTestId("review-score-slot")).toHaveRole("img");
      expect(screen.getByTestId("review-score-slot")).toHaveAccessibleName(/6.*2/);
      expect(screen.getByTestId("review-score-slot").textContent).toContain("✗ 2");

      fireEvent.click(screen.getByTestId("review-bar-prev-btn"));
      expect(onPrev).toHaveBeenCalledTimes(1);
      fireEvent.click(screen.getByTestId("review-bar-defer-btn"));
      expect(onDefer).toHaveBeenCalledTimes(1);

      // Toggle scratchpad drawer open
      expect(screen.queryByTestId("inline-scratchpad-drawer")).toBeNull();
      const toggleBtn = screen.getByTestId("review-scratchpad-toggle-btn");
      fireEvent.click(toggleBtn);
      expect(toggleBtn).toHaveAttribute("aria-expanded", "true");
      const drawer = screen.getByTestId("inline-scratchpad-drawer");
      expect(drawer).toBeVisible();

      // Zero manual Save button
      const saveButtons = Array.from(drawer.querySelectorAll("button")).filter((btn) =>
        /保存|save/i.test(btn.textContent ?? ""),
      );
      expect(saveButtons).toHaveLength(0);

      // Typing auto-saves after debounce to sessionStorage + callback
      const textarea = screen.getByTestId("scratchpad-textarea");
      fireEvent.change(textarea, { target: { value: "det(A - λI) = 0 => λ = 2, 5" } });
      expect(onScratchpadChange).not.toHaveBeenCalled();

      act(() => {
        vi.advanceTimersByTime(300);
      });
      expect(onScratchpadChange).toHaveBeenCalledWith(
        expect.objectContaining({ text: "det(A - λI) = 0 => λ = 2, 5" }),
      );
      const storedRaw = window.sessionStorage.getItem(`${SCRATCHPAD_STORAGE_PREFIX}808`);
      expect(storedRaw).toContain("det(A - λI) = 0");

      // Keyboard height resize works cleanly
      const resizeHandle = screen.getByTestId("scratchpad-resize-handle");
      const beforeHeight = Number(resizeHandle.getAttribute("aria-valuenow"));
      fireEvent.keyDown(resizeHandle, { key: "ArrowUp" });
      expect(Number(resizeHandle.getAttribute("aria-valuenow"))).toBeGreaterThan(beforeHeight);

      // Remounting standalone drawer restores persisted draft from sessionStorage and isolates per cardId
      cleanup();
      const { rerender } = render(<InlineScratchpadDrawer cardId={808} open={true} debounceMs={50} />);
      expect((screen.getByTestId("scratchpad-textarea") as HTMLTextAreaElement).value).toBe(
        "det(A - λI) = 0 => λ = 2, 5",
      );
      rerender(<InlineScratchpadDrawer cardId={909} open={true} debounceMs={50} />);
      expect((screen.getByTestId("scratchpad-textarea") as HTMLTextAreaElement).value).toBe("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("6. TokenSavingsTrustPill renders calm low-saturation capsule with zero anxiety copy and expandable details", () => {
    const { rerender } = render(
      <TokenSavingsTrustPill
        summary={{
          mode: "local_zero_token",
          cache_hit_ratio: 1,
          estimated_tokens_saved: 860,
          human_label_zh: "本地 SymPy 零消耗",
          detail_zh: "由本地 SymPy 确定性引擎直接完成，零云端消耗。",
        }}
      />,
    );

    const pill = screen.getByTestId("token-savings-trust-pill");
    const trigger = screen.getByTestId("token-savings-trust-trigger");
    expect(pill).toHaveAttribute("data-anxiety-free", "true");
    expect(trigger.textContent).toContain("本地 SymPy 零消耗");
    expect(screen.queryByTestId("token-savings-trust-details")).toBeNull();

    // Expand via click
    fireEvent.click(trigger);
    const details = screen.getByTestId("token-savings-trust-details");
    expect(details).toBeVisible();
    expect(details.textContent).toContain("860 tok");

    // Zero red warnings or balance/top-up/countdown anxiety words
    const fullText = pill.textContent ?? "";
    expect(fullText).not.toMatch(/余额|充值|倒计时|警告|balance|top up|countdown|expired/i);
    expect(trigger.className).not.toMatch(/\b(?:destructive|danger|red-)\b/);

    // Prefix cache hit mode & right-edge viewport anchor
    rerender(
      <TokenSavingsTrustPill
        mode="cache_hit"
        cacheHitRatio={0.88}
        estimatedTokensSaved={740}
        defaultOpen
        align="right"
      />,
    );
    expect(screen.getByTestId("token-savings-trust-trigger").textContent).toContain("88%");
    const rightDetails = screen.getByTestId("token-savings-trust-details");
    expect(rightDetails).toHaveAttribute("data-popover-align", "right");
    expect(rightDetails.className).toContain("right-0");
    expect(rightDetails.className).not.toContain("left-0");
  });

  it("7. LetterpressStudyReceiptCard renders warm parchment receipt with <=3 metrics, 1 thin-bar chart, lit stamp, and zero neon dark BI styling", () => {
    render(
      <LetterpressStudyReceiptCard
        dateLabel="2026-12-18"
        receiptNumber="NO. 0140"
        metrics={[
          { id: "m1", label: "今日复习", value: "15", unit: "张" },
          { id: "m2", label: "专注时长", value: "22", unit: "分钟" },
          { id: "m3", label: "稳固率", value: "93%" },
          { id: "m4", label: "多余指标应被裁掉", value: "999" },
        ]}
        distribution={[
          { id: "solid", label: "稳固", value: 11, tone: "sage" },
          { id: "mid", label: "巩固中", value: 3, tone: "ochre" },
          { id: "revisit", label: "回看", value: 1, tone: "terracotta" },
        ]}
        litKnowledgePoints={["拉格朗日中值定理", "正交对角化"]}
      />,
    );

    const card = screen.getByTestId("letterpress-study-receipt-card");
    expect(card).toHaveAttribute("data-surface-aesthetic", "warm-letterpress");
    expect(card).toHaveAttribute("data-chart-count", "1");
    expect(card.className).toContain("bg-background");
    expect(card.className).not.toMatch(/\b(?:bg-black|bg-slate-9|purple|violet|fuchsia|cyan|shadow-\[)\b/);

    // Hard editorial cap: strictly 3 key metrics (4th metric excluded)
    const metricsGrid = screen.getByTestId("letterpress-key-metrics");
    expect(metricsGrid.querySelectorAll('[data-testid^="letterpress-metric-"]')).toHaveLength(3);
    expect(card.textContent).not.toContain("多余指标应被裁掉");

    // Strictly 1 thin-bar distribution chart with terracotta/ochre/sage semantic tones
    expect(screen.getByTestId("letterpress-distribution-chart")).toBeVisible();
    expect(screen.getByTestId("letterpress-bar-solid")).toHaveAttribute("data-bar-tone", "sage");
    expect(screen.getByTestId("letterpress-bar-mid")).toHaveAttribute("data-bar-tone", "ochre");
    expect(screen.getByTestId("letterpress-bar-revisit")).toHaveAttribute("data-bar-tone", "terracotta");

    // Today's lit knowledge-point letterpress stamp
    const stamp = screen.getByTestId("letterpress-kp-stamp");
    expect(stamp.textContent).toContain("拉格朗日中值定理");
    expect(stamp.textContent).toContain("正交对角化");
    expect(stamp.textContent).toContain("已点亮");
  });

  it("8. Regression guards: ReviewRatings prev/self-grade, TokenSavings hover+click/NaN, ImageOcclusion dialogs/repeat/controlled-peek, Scratchpad cardId=0, FSRS card switch, Banner rollback, Receipt NaN/zero", async () => {
    // 8a. ReviewRatings: canGoPrev=false disables prev even when onPrevCard is provided;
    //     self-graded card (correct=null) rates "good" (not "again") on primary bar button;
    //     NaN session score counts never render "NaN".
    const onPrev = vi.fn();
    const rate = vi.fn().mockResolvedValue(undefined);
    const showReference = vi.fn().mockResolvedValue(undefined);
    const { rerender: rerenderRatings } = render(
      <ReviewRatings
        answer="proof"
        busy={false}
        conflict={false}
        correct={null}
        pending={{ current: false }}
        question={{ entry: { id: 1 } } as never}
        rate={rate}
        reference={{ correct_answer: "proof", explanation: "" }}
        rubricGrade={null}
        showReference={showReference}
        submission={{ current: null }}
        t={
          ((k: string, opts?: Record<string, unknown>) =>
            typeof opts?.defaultValue === "string" ? opts.defaultValue : k) as unknown as Parameters<
            typeof ReviewRatings
          >[0]["t"]
        }
        transferVerdict={null}
        onPrevCard={onPrev}
        canGoPrev={false}
        sessionCorrectCount={Number.NaN}
        sessionIncorrectCount={Number.NaN}
      />,
    );
    expect(screen.getByTestId("review-bar-prev-btn")).toBeDisabled();
    expect(screen.getByTestId("review-score-slot").textContent).not.toContain("NaN");
    expect(screen.getByTestId("review-score-slot").textContent).toContain("✓ 0");
    fireEvent.click(screen.getByTestId("review-bar-primary-btn"));
    expect(rate).toHaveBeenCalledWith("good", false, true);
    cleanup();
    void rerenderRatings;

    // 8b. TokenSavingsTrustPill: click closes even while hovered, outside-click dismisses,
    //     NaN inputs never render "NaN", compact_turn doesn't show "0%" badge, popover is absolute.
    render(
      <TokenSavingsTrustPill
        mode="compact_turn"
        cacheHitRatio={Number.NaN}
        estimatedTokensSaved={640}
      />,
    );
    const pill = screen.getByTestId("token-savings-trust-pill");
    const trigger = screen.getByTestId("token-savings-trust-trigger");
    fireEvent.mouseEnter(pill);
    const hoverDetails = screen.getByTestId("token-savings-trust-details");
    expect(hoverDetails.className).toContain("absolute");
    expect(hoverDetails).toHaveAttribute("data-popover-align", "left");
    expect(hoverDetails.className).toContain("left-0");
    expect(hoverDetails.className).not.toContain("right-0");
    expect(hoverDetails.textContent).not.toContain("NaN");
    expect(hoverDetails.textContent).not.toContain("0%");
    // Click once to pin, click again while still hovered -> MUST close immediately
    fireEvent.click(trigger);
    fireEvent.click(trigger);
    expect(screen.queryByTestId("token-savings-trust-details")).toBeNull();
    // Click to pin, then pointerdown outside -> dismisses cleanly
    fireEvent.click(trigger);
    expect(screen.getByTestId("token-savings-trust-details")).toBeVisible();
    expect(screen.getByTestId("token-savings-trust-details").className).toContain("before:-top-2");
    fireEvent.pointerDown(document.body);
    expect(screen.queryByTestId("token-savings-trust-details")).toBeNull();
    cleanup();

    // compact_turn with 0 saved tokens renders calm label without awkward "0 Token"
    render(<TokenSavingsTrustPill mode="compact_turn" estimatedTokensSaved={0} />);
    expect(screen.getByTestId("token-savings-trust-trigger").textContent).not.toContain("0 Token");
    cleanup();

    // 8c. ImageOcclusionReviewCard: ignores Alt+T repeat, open role="dialog", contenteditable="",
    //     and clears prior individual peek masks when controlled reveal hides masks.
    const occlusion = {
      image_data_url: "data:image/png;base64,AAA",
      boxes: [{ id: "m1", x0: 0.1, y0: 0.1, x1: 0.4, y1: 0.4, label: "Alpha" }],
      active_box_id: "m1",
      mode: "hide_all_guess_one" as const,
    };
    let controlledRevealed = false;
    const onToggleReveal = vi.fn(() => {
      controlledRevealed = !controlledRevealed;
    });
    const { rerender: rerenderOcc } = render(
      <div>
        <div data-testid="ce-empty" contentEditable tabIndex={0} />
        <div role="dialog" data-testid="open-modal" />
        <ImageOcclusionReviewCard
          occlusion={occlusion}
          revealed={controlledRevealed}
          onToggleReveal={onToggleReveal}
        />
      </div>,
    );
    // Open dialog blocks Alt+T
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true });
    expect(onToggleReveal).not.toHaveBeenCalled();

    // Remove modal, check contenteditable="" exemption and event.repeat exemption
    rerenderOcc(
      <div>
        <div data-testid="ce-empty" contentEditable tabIndex={0} />
        <ImageOcclusionReviewCard
          occlusion={occlusion}
          revealed={controlledRevealed}
          onToggleReveal={onToggleReveal}
        />
      </div>,
    );
    const ce = screen.getByTestId("ce-empty");
    ce.focus();
    fireEvent.keyDown(ce, { key: "t", code: "KeyT", altKey: true });
    expect(onToggleReveal).not.toHaveBeenCalled();
    ce.blur();
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true, repeat: true });
    expect(onToggleReveal).not.toHaveBeenCalled();

    // Peek m1, then Alt+T reveal -> Alt+T hide -> m1 MUST be covered again (no ghost peek)
    fireEvent.click(screen.getByTestId("occlusion-mask-m1"));
    expect(screen.getByTestId("occlusion-mask-m1")).toHaveAttribute("data-uncovered", "true");
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true });
    rerenderOcc(
      <ImageOcclusionReviewCard
        occlusion={occlusion}
        revealed={controlledRevealed}
        onToggleReveal={onToggleReveal}
      />,
    );
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true });
    rerenderOcc(
      <ImageOcclusionReviewCard
        occlusion={occlusion}
        revealed={controlledRevealed}
        onToggleReveal={onToggleReveal}
      />,
    );
    expect(screen.getByTestId("occlusion-mask-m1")).toHaveAttribute("data-uncovered", "false");
    cleanup();

    // 8c-ii. Uncontrolled ImageOcclusionReviewCard (how WrittenAnswer mounts it) MUST follow
    //        authoritative parent `revealed` prop transitions even after local Alt+T toggles
    const { rerender: rerenderUncontrolledOcc } = render(
      <ImageOcclusionReviewCard occlusion={occlusion} revealed={false} />,
    );
    // Toggle local override true -> false via Alt+T
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true });
    expect(screen.getByTestId("image-occlusion-review-card")).toHaveAttribute(
      "data-occlusion-revealed",
      "true",
    );
    fireEvent.keyDown(window, { key: "t", code: "KeyT", altKey: true });
    expect(screen.getByTestId("image-occlusion-review-card")).toHaveAttribute(
      "data-occlusion-revealed",
      "false",
    );
    // Parent submits answer -> revealed transitions false -> true: masks MUST uncover!
    rerenderUncontrolledOcc(<ImageOcclusionReviewCard occlusion={occlusion} revealed={true} />);
    expect(screen.getByTestId("image-occlusion-review-card")).toHaveAttribute(
      "data-occlusion-revealed",
      "true",
    );
    expect(screen.getByTestId("occlusion-mask-m1")).toHaveAttribute("data-uncovered", "true");
    // Parent retries wrong answer -> revealed transitions true -> false: masks MUST re-cover!
    rerenderUncontrolledOcc(<ImageOcclusionReviewCard occlusion={occlusion} revealed={false} />);
    expect(screen.getByTestId("image-occlusion-review-card")).toHaveAttribute(
      "data-occlusion-revealed",
      "false",
    );
    expect(screen.getByTestId("occlusion-mask-m1")).toHaveAttribute("data-uncovered", "false");
    cleanup();

    // 8d. InlineScratchpadDrawer: cardId=0 isolates to key ...0 (not ...active) and clear removes storage
    vi.useFakeTimers();
    try {
      render(<InlineScratchpadDrawer cardId={0} open={true} debounceMs={50} />);
      fireEvent.change(screen.getByTestId("scratchpad-textarea"), { target: { value: "zero-id" } });
      act(() => {
        vi.advanceTimersByTime(60);
      });
      expect(window.sessionStorage.getItem(`${SCRATCHPAD_STORAGE_PREFIX}0`)).toContain("zero-id");
      expect(window.sessionStorage.getItem(`${SCRATCHPAD_STORAGE_PREFIX}active`)).toBeNull();
      fireEvent.click(screen.getByTestId("scratchpad-clear-btn"));
      act(() => {
        vi.advanceTimersByTime(60);
      });
      expect(window.sessionStorage.getItem(`${SCRATCHPAD_STORAGE_PREFIX}0`)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
    cleanup();

    // 8e. GentleBacklogRecoveryBanner zero-overdue comeback copy (matching backlog_recovery.py)
    //     + forceVisible preview + rollback on rejected toggle
    const { rerender: rerenderBanner } = render(
      <GentleBacklogRecoveryBanner overdueCount={0} daysSinceLastReview={4} />,
    );
    const zeroBanner = screen.getByTestId("gentle-backlog-recovery-banner");
    expect(zeroBanner.textContent).toContain("欢迎回来");
    expect(zeroBanner.textContent).toContain("暂无积压到期卡");
    expect(zeroBanner.textContent).not.toContain("15");
    expect(zeroBanner.textContent).not.toContain("0 张");
    expect(zeroBanner.textContent).not.toMatch(/\bFSRS\b/);
    // Zero-backlog welcome-back notice omits the "Enable gentle recovery" button when inactive
    expect(screen.queryByTestId("gentle-recovery-toggle-btn")).toBeNull();

    rerenderBanner(
      <GentleBacklogRecoveryBanner overdueCount={0} daysSinceLastReview={0} forceVisible />,
    );
    expect(screen.getByTestId("gentle-backlog-recovery-banner").textContent).toContain("15");
    expect(screen.getByTestId("gentle-recovery-toggle-btn")).toBeVisible();
    cleanup();

    const failingToggle = vi.fn().mockRejectedValue(new Error("network"));
    render(
      <GentleBacklogRecoveryBanner
        overdueCount={50}
        daysSinceLastReview={4}
        onToggleRecovery={failingToggle}
      />,
    );
    const bannerBtn = screen.getByTestId("gentle-recovery-toggle-btn");
    fireEvent.click(bannerBtn);
    await waitFor(() => expect(failingToggle).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(bannerBtn).toHaveAttribute("aria-pressed", "false"));
    cleanup();

    // 8f. FsrsAdvancedSchedulingPanel resets nudge input when activeCardId changes & handles Infinity/fractional
    expect(clampSafeIntervalDays(Number.POSITIVE_INFINITY, 10)).toMatchObject({
      appliedDays: 30,
      clamped: true,
      clampReason: "above_safe_max",
    });
    expect(clampSafeIntervalDays(16.5, 5.5)).toMatchObject({
      appliedDays: 16.5,
      safeMaxDays: 16.5,
      clamped: false,
    });
    const { rerender: rerenderFsrs } = render(
      <FsrsAdvancedSchedulingPanel
        profile={null}
        activeCardId={101}
        activeCardIntervalDays={10}
      />,
    );
    const fsrsDrawer = screen.getByTestId("fsrs-advanced-scheduling-drawer") as HTMLDetailsElement;
    fsrsDrawer.open = true;
    fireEvent(fsrsDrawer, new Event("toggle"));
    const inputEl = (await screen.findByTestId("fsrs-interval-nudge-input")) as HTMLInputElement;
    fireEvent.change(inputEl, { target: { value: "" } });
    expect(inputEl.value).toBe("");
    expect(screen.getByTestId("fsrs-interval-nudge-apply-btn")).toBeDisabled();
    fireEvent.change(inputEl, { target: { value: "25" } });
    rerenderFsrs(
      <FsrsAdvancedSchedulingPanel
        profile={null}
        activeCardId={202}
        activeCardIntervalDays={5.5}
        activeCardStability={Number.NaN}
        activeCardDifficulty={Number.POSITIVE_INFINITY}
      />,
    );
    expect((screen.getByTestId("fsrs-interval-nudge-input") as HTMLInputElement).value).toBe("5.5");
    expect(fsrsDrawer.textContent).not.toContain("NaN");
    expect(fsrsDrawer.textContent).not.toContain("Infinity");
    cleanup();

    // 8g. LetterpressStudyReceiptCard: NaN distribution & 0-value bar & blank stamps & 2-metric grid
    render(
      <LetterpressStudyReceiptCard
        dateLabel="2026-12-18"
        metrics={[
          { id: "m1", label: "今日复习", value: "12" },
          { id: "m2", label: "稳固率", value: "90%" },
        ]}
        distribution={[
          { id: "ok", label: "稳固", value: 10, tone: "sage" },
          { id: "zero", label: "待回看", value: 0, tone: "terracotta" },
          { id: "bad", label: "异常值", value: Number.NaN, tone: "ochre" },
        ]}
        litKnowledgePoints={["   ", ""]}
      />,
    );
    const receipt = screen.getByTestId("letterpress-study-receipt-card");
    expect(receipt.textContent).not.toContain("NaN");
    expect(screen.getByTestId("letterpress-key-metrics").className).toContain("grid-cols-2");
    expect(screen.getByTestId("letterpress-bar-zero").style.width).toBe("0%");
    expect(screen.queryByTestId("letterpress-kp-stamp")).toBeNull();
  });

  it("keeps each bar proportional to its labeled share of the full bank", () => {
    render(
      <LetterpressStudyReceiptCard
        distribution={[
          { id: "minority", label: "Flagged", value: 1 },
          { id: "other", label: "Other items", value: 99 },
        ]}
      />,
    );
    expect(screen.getByTestId("letterpress-bar-minority").style.width).toBe("1%");
    expect(screen.getByTestId("letterpress-bar-other").style.width).toBe("99%");
    expect(screen.queryByTestId("letterpress-key-metrics")).toBeNull();
  });

  it("omits a learning receipt without any actual activity", () => {
    render(<LetterpressStudyReceiptCard />);
    expect(screen.queryByTestId("letterpress-study-receipt-card")).toBeNull();
  });
});
