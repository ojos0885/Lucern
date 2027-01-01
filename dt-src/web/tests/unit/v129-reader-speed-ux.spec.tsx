import React, { useRef } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import zhApp from "@/locales/zh/app.json";
import { browserStorage } from "@/shared/storage";
import {
  READER_FAST_FOLLOWUP_EVENT,
  readLocalSelfRatings,
  readReadingAskGear,
  type FastAskTurn,
} from "@/lib/reading-fast-ask";
import {
  focusAmberAnchor,
  loadAmberAnchors,
  usePageAmberAnchors,
  type AmberAnchorItem,
} from "@/lib/reading-amber-anchors";
import {
  publishObservedVisualState,
  clearObservedVisualState,
} from "@/lib/visual-state-store";
import { AnnotationPopover } from "@/components/reading/AnnotationPopover";
import { AnnotationLayer } from "@/components/reading/AnnotationLayer";
import { PdfSnipActions } from "@/components/reading/PdfSnipActions";
import { AnswerSelectionFollowUpPopover } from "@/components/reading/workspace/AnswerSelectionFollowUpPopover";
import {
  FastAskThread,
  normalizeConceptCapsuleMath,
} from "@/components/reading/workspace/FastAskThread";
import { useReadingFastAsk } from "@/components/reading/workspace/useReadingFastAsk";
import {
  CompanionFooterSlot,
  resolveCompanionFooterSlot,
} from "@/components/reading/workspace/CompanionFooterSlot";
import { ChromeToolButton } from "@/components/reading/workspace/WorkspaceChrome";
import { HeaderButton } from "@/components/reading/ReaderPaneChrome";
import { ExperienceQuickHooksCard } from "@/components/reading/workspace/ExperienceQuickHooksCard";
import { SampleExperienceShowcase } from "@/components/reading/workspace/SampleExperienceShowcase";
import { QuickstartSamplePackCard } from "@/components/learning/QuickstartSamplePackCard";
import * as exportApi from "@/lib/practice-export-api";
import { PanelLeftOpen, Network } from "lucide-react";

const mockPush = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

const composerCapture = vi.hoisted(() => ({
  onSubmit: null as ((sub: { content: string; attachments: unknown[]; historyReferences: string[]; notebookReferences: unknown[]; bookReferences: unknown[]; questionNotebookReferences: unknown[]; memoryReferences: unknown[] }) => void) | null,
  sendMessage: vi.fn(),
  cancelStreamingTurn: vi.fn(),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      knowledgeBases: [],
      llmSelection: null,
      personaSelection: "",
      resourceSelection: { skills: [], mcp: [] },
      workspaceId: "ws-speed",
      sessionId: "sess-speed",
      isStreaming: false,
      language: "zh",
    },
    sendMessage: composerCapture.sendMessage,
    submitUserReply: vi.fn(),
    cancelStreamingTurn: composerCapture.cancelStreamingTurn,
    reconnectStream: vi.fn(),
    abandonAndResendStream: vi.fn(),
    setKBs: vi.fn(),
    setLLMSelection: vi.fn(),
    setPersonaSelection: vi.fn(),
    setResourceSelection: vi.fn(),
  }),
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: "" }),
}));

vi.mock("@/hooks/useComposerResources", () => ({
  useComposerResources: () => ({ skills: [], mcp: [] }),
}));

vi.mock("@/hooks/useWorkspaceChatActions", () => ({
  useWorkspaceChatActions: () => ({
    capabilities: [],
    activeCapabilityValue: "",
    selectCapability: vi.fn(),
  }),
}));

vi.mock("@/components/chat/home/StandaloneComposer", () => ({
  default: (props: { scopeSelector?: React.ReactNode; onSubmit: typeof composerCapture.onSubmit; inputPlaceholder?: string; onCancelStreaming?: () => void; isStreaming?: boolean }) => {
    composerCapture.onSubmit = props.onSubmit;
    return (
      <div data-testid="mock-standalone-composer" data-placeholder={props.inputPlaceholder ?? ""}>
        {props.scopeSelector}
        <button
          type="button"
          data-testid="mock-submit-btn"
          onClick={() =>
            props.onSubmit?.({
              content: "为什么闭区间连续？",
              attachments: [],
              historyReferences: [],
              notebookReferences: [],
              bookReferences: [],
              questionNotebookReferences: [],
              memoryReferences: [],
            })
          }
        >
          send
        </button>
        {props.isStreaming && (
          <button
            type="button"
            data-testid="mock-cancel-btn"
            onClick={() => props.onCancelStreaming?.()}
          >
            cancel
          </button>
        )}
      </div>
    );
  },
}));

const { ReadingComposer } = await import(
  "@/components/reading/workspace/ReadingComposer"
);

describe("v1.2.9 Reader Speed UX 4-Piece Suite", () => {
  beforeEach(async () => {
    const i18n = initI18n("en");
    if (!i18n.hasResourceBundle("zh", "app")) {
      i18n.addResourceBundle("zh", "app", zhApp, true, true);
    }
    await i18n.changeLanguage("zh");
    window.localStorage.clear();
    window.sessionStorage.clear();
    clearObservedVisualState(undefined, "sess-speed");
    composerCapture.sendMessage.mockClear();
    composerCapture.cancelStreamingTurn.mockClear();
    mockPush.mockClear();
  });

  afterEach(async () => {
    cleanup();
    await initI18n("en").changeLanguage("en");
    vi.restoreAllMocks();
  });

  it("1. Dual-gear switch defaults to 快速直觉, persists locally, has zero quota/cost digits, and routes fast vs deep", () => {
    const onSubmitFastAsk = vi.fn();
    render(
      <ReadingComposer
        placeholder="Ask"
        selection={{ quote: "拉格朗日中值定理", locator: 2 }}
        onSent={vi.fn()}
        onRemoveSelection={vi.fn()}
        linkedSessionIds={[]}
        activeLocator={2}
        onSubmitFastAsk={onSubmitFastAsk}
        hideObservedVisualChip
      />,
    );

    const gearSwitch = screen.getByTestId("reading-ask-gear-switch");
    const fastBtn = screen.getByTestId("reading-gear-fast");
    const deepBtn = screen.getByTestId("reading-gear-deep");

    expect(fastBtn.getAttribute("aria-checked")).toBe("true");
    expect(deepBtn.getAttribute("aria-checked")).toBe("false");
    expect(fastBtn.textContent).toBe("快速直觉");
    expect(deepBtn.textContent).toBe("深度推导");
    // Hard redline: zero quota/credit/cost numbers on mode toggle buttons
    expect(gearSwitch.textContent).not.toMatch(/\d|点数|额度|积分|\$|¥|credit|token/i);

    // Submitting in fast gear routes to /api/chat/btw/stream callback, NOT heavy sendMessage
    fireEvent.click(screen.getByTestId("mock-submit-btn"));
    expect(onSubmitFastAsk).toHaveBeenCalledWith({
      question: "为什么闭区间连续？",
      quote: "拉格朗日中值定理",
      locator: 2,
      includeBook: true,
    });
    expect(composerCapture.sendMessage).not.toHaveBeenCalled();

    // Web requests must show the tool-capable mode before sending anything.
    const webScope = document.querySelector('[data-scope="web"]')!;
    fireEvent.click(webScope);
    expect(deepBtn.getAttribute("aria-checked")).toBe("true");
    expect(composerCapture.sendMessage).not.toHaveBeenCalled();
    fireEvent.click(fastBtn);
    expect(document.querySelector('[data-scope="book"]')?.getAttribute("aria-checked")).toBe("true");

    // Switch to deep gear -> persisted & routes to sendMessage
    fireEvent.click(deepBtn);
    expect(deepBtn.getAttribute("aria-checked")).toBe("true");
    expect(readReadingAskGear()).toBe("deep");

    fireEvent.click(screen.getByTestId("mock-submit-btn"));
    expect(composerCapture.sendMessage).toHaveBeenCalledTimes(1);
  });

  it("2. FastAskThread renders KaTeX prereq capsules with zero raw $ LaTeX, triggers follow-ups, upgrades, and local-only self-rating without FSRS", () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const onAskPrereq = vi.fn();
    const onUpgrade = vi.fn();
    const onRate = vi.fn();
    const onRephrase = vi.fn();
    const onJumpToAnchor = vi.fn();

    expect(normalizeConceptCapsuleMath("导数斜率 $ f'(\\xi) $")).toBe("导数斜率 $f'(\\xi)$");

    const turn: FastAskTurn = {
      id: "turn-1",
      referenceLocators: [2, 3, 4],
      question: "为什么必须闭区间连续？",
      contextExcerpt: "在闭区间 [a, b] 上连续",
      locator: 2,
      answer: "闭区间 $[a,b]$ 连续保证端点不跳变，内部切线斜率 $f'(\\xi)$ 必与割线平行 [p.2]。另见 [p.3] 和未核实的 [p.9]。",
      streaming: false,
      prereqConcepts: [
        { id: "p1", label: "罗尔定理", question: "讲讲罗尔定理" },
        { id: "p2", label: "切线斜率 $f'(\\xi)$", question: "讲讲切线斜率" },
        { id: "p3", label: "特征方程 $\\det(A-\\lambda I)=0$", question: "讲讲特征方程" },
      ],
      status: "ok",
      source: "llm",
      selfRating: null,
      anchor: {
        anchorId: "amber-1",
        materialId: "mat-1",
        locator: 2,
        rects: [[0.1, 0.2, 0.8, 0.26]],
        quote: "在闭区间 [a, b] 上连续",
      },
    };

    const { rerender } = render(
      <FastAskThread
        turns={[turn]}
        onAskPrereq={onAskPrereq}
        onUpgrade={onUpgrade}
        onRate={onRate}
        onRephrase={onRephrase}
        onCancel={vi.fn()}
        onClear={vi.fn()}
        onJumpToAnchor={onJumpToAnchor}
      />,
    );

    // Prereq capsules MUST render via KaTeX without exposing raw `$...$`
    const prereqContainer = screen.getByTestId("fast-ask-prereq-concepts");
    expect(prereqContainer.textContent).not.toContain("$");
    expect(prereqContainer.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);

    // Clicking a prereq capsule fires follow-up immediately
    fireEvent.click(screen.getByTestId("fast-ask-prereq-p2"));
    expect(onAskPrereq).toHaveBeenCalledWith(turn.prereqConcepts[1], turn);

    // All 3 on-demand upgrade chips hand off with turn context
    fireEvent.click(screen.getByTestId("fast-ask-upgrade-derivation"));
    fireEvent.click(screen.getByTestId("fast-ask-upgrade-visual"));
    fireEvent.click(screen.getByTestId("fast-ask-upgrade-quiz"));
    expect(onUpgrade).toHaveBeenNthCalledWith(1, "derivation", turn);
    expect(onUpgrade).toHaveBeenNthCalledWith(2, "visual", turn);
    expect(onUpgrade).toHaveBeenNthCalledWith(3, "quiz", turn);

    // Clicking anchor badge jumps back to PDF amber anchor
    fireEvent.click(screen.getByTestId("fast-ask-anchor-btn-turn-1"));
    expect(onJumpToAnchor).toHaveBeenCalledWith(turn.anchor);
    fireEvent.click(screen.getByTestId("fast-ask-anchor-btn-turn-1-p3"));
    expect(onJumpToAnchor).toHaveBeenLastCalledWith({
      anchorId: "", materialId: "mat-1", locator: 3, rects: [], quote: "",
    });
    const inline = screen.getByTestId("fast-ask-inline-source-3");
    fireEvent.click(inline);
    expect(onJumpToAnchor).toHaveBeenLastCalledWith(expect.objectContaining({ locator: 3 }));
    expect(screen.queryByTestId("fast-ask-inline-source-9")).toBeNull();
    expect(screen.queryByTestId("fast-ask-inline-source-4")).toBeNull();
    expect(screen.queryByTestId("fast-ask-anchor-btn-turn-1-p4")).toBeNull();
    expect(screen.queryByTestId("fast-ask-anchor-btn-turn-1-p9")).toBeNull();

    // Local self-rating: 懂了 never calls FSRS/network
    fireEvent.click(screen.getByTestId("fast-ask-rate-understood-turn-1"));
    expect(onRate).toHaveBeenCalledWith("turn-1", "understood");
    expect(fetchSpy).not.toHaveBeenCalled();

    // 没懂 expands rephrase + rigorous derivation actions
    rerender(
      <FastAskThread
        turns={[{ ...turn, selfRating: "confused" }]}
        onAskPrereq={onAskPrereq}
        onUpgrade={onUpgrade}
        onRate={onRate}
        onRephrase={onRephrase}
        onCancel={vi.fn()}
        onClear={vi.fn()}
        onJumpToAnchor={onJumpToAnchor}
      />,
    );
    expect(screen.getByTestId("fast-ask-confused-guide")).toBeTruthy();
    fireEvent.click(screen.getByTestId("fast-ask-confused-rephrase-btn"));
    expect(onRephrase).toHaveBeenCalledTimes(1);
    expect(readLocalSelfRatings("mat-1")).toEqual({});
  });

  it("3. Zero-typing follow-up works on PDF text selection (AnnotationPopover) + PDF area snip (PdfSnipActions) + AI answer selection + persistent warm amber anchors", () => {
    // Entry #1: PDF text selection popover
    const onQuickFollowUp = vi.fn();
    render(
      <AnnotationPopover
        anchor={{ x: 240, y: 180 }}
        quote="f(b) - f(a) = f'(ξ)(b - a)"
        onHighlight={vi.fn()}
        onNote={vi.fn()}
        onCitation={vi.fn()}
        onAsk={vi.fn()}
        onQuickFollowUp={onQuickFollowUp}
        onDismiss={vi.fn()}
      />,
    );

    const trigger = screen.getByTestId("popover-quick-followup-trigger");
    expect(trigger.textContent).toContain("追问");
    expect(document.querySelector('[data-v130-extension-slot="reserved"]')).toBeTruthy();

    fireEvent.click(trigger);
    expect(screen.getByTestId("popover-followup-chip-plain").textContent).toBe("说人话解释");
    expect(screen.getByTestId("popover-followup-chip-example").textContent).toBe("举个具体例子");
    expect(screen.getByTestId("popover-followup-chip-why_step").textContent).toBe("为什么要这一步？");
    expect(screen.getByTestId("popover-followup-chip-compare").textContent).toBe("和常见做法有啥区别？");

    const customInput = screen.getByTestId("popover-followup-custom-input");
    fireEvent.change(customInput, { target: { value: "这里为什么不要求端点可导？" } });
    fireEvent.keyDown(customInput, { key: "Enter" });
    expect(onQuickFollowUp).toHaveBeenCalledWith("这里为什么不要求端点可导？");

    cleanup();

    // Entry #2: PDF area snip formula capture -> persists amber anchor & dispatches follow-up
    const followUpEvents: CustomEvent[] = [];
    const onFollowUpEvent = (ev: Event) => followUpEvents.push(ev as CustomEvent);
    window.addEventListener(READER_FAST_FOLLOWUP_EVENT, onFollowUpEvent);

    render(
      <PdfSnipActions
        materialId="mat-calc-1"
        materialTitle="高等数学"
        initialCapture={{
          locator: 2,
          dataUrl: "data:image/png;base64,iVBORw0KGgo=",
          normRect: [0.12, 0.3, 0.78, 0.42],
          bbox: [120, 300, 780, 420],
          screenRect: { left: 100, top: 200, width: 220, height: 60 },
        }}
        onDismiss={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("snip-quick-followup-trigger"));
    fireEvent.click(screen.getByTestId("snip-followup-chip-why_step"));
    window.removeEventListener(READER_FAST_FOLLOWUP_EVENT, onFollowUpEvent);

    expect(followUpEvents).toHaveLength(1);
    expect(followUpEvents[0].detail.source).toBe("snip");
    expect(followUpEvents[0].detail.locator).toBe(2);
    expect(followUpEvents[0].detail.imageBase64).toBe("iVBORw0KGgo=");

    // Persistent amber anchor survives reopen (re-read from browserStorage)
    const persisted = loadAmberAnchors("mat-calc-1");
    expect(persisted).toHaveLength(1);
    expect(persisted[0].locator).toBe(2);
    expect(persisted[0].rects[0]).toEqual([0.12, 0.3, 0.78, 0.42]);

    cleanup();

    // Amber anchor renders via semantic CSS tokens only (no hardcoded hex) & micro-pulses when focused
    const anchor: AmberAnchorItem = persisted[0];
    const { container } = render(
      <AnnotationLayer
        annotations={[]}
        amberAnchors={[anchor]}
        pulsingAmberAnchorId={anchor.anchorId}
      />,
    );
    const mark = container.querySelector<HTMLElement>(`[data-amber-anchor="${anchor.anchorId}"]`);
    expect(mark).toBeTruthy();
    expect(mark?.dataset.amberPulsing).toBe("true");
    expect(mark?.style.background).toContain("var(--warning)");
    expect(mark?.style.background).not.toMatch(/#[0-9a-f]{3,8}/i);

    cleanup();

    // Entry #3: Right AI answer secondary text selection
    const onAnswerFollowUp = vi.fn();
    function AnswerSelectionHarness() {
      const ref = useRef<HTMLDivElement | null>(null);
      return (
        <div>
          <div ref={ref} data-chat-scroll-root="true">
            <div data-ai-answer-body="true">
              <p data-testid="ai-prose">切线斜率等于两端点割线斜率</p>
            </div>
          </div>
          <AnswerSelectionFollowUpPopover
            containerRef={ref}
            onSubmitFollowUp={onAnswerFollowUp}
          />
        </div>
      );
    }

    render(<AnswerSelectionHarness />);
    const proseNode = screen.getByTestId("ai-prose").firstChild!;
    const range = document.createRange();
    range.setStart(proseNode, 0);
    range.setEnd(proseNode, 6);
    range.getBoundingClientRect = () => ({
      left: 320,
      top: 240,
      right: 420,
      bottom: 260,
      width: 100,
      height: 20,
      x: 320,
      y: 240,
      toJSON: () => ({}),
    });
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    fireEvent.mouseUp(screen.getByTestId("ai-prose"));

    fireEvent.click(screen.getByTestId("answer-selection-followup-trigger"));
    fireEvent.click(screen.getByTestId("answer-selection-followup-chip-example"));
    expect(onAnswerFollowUp).toHaveBeenCalledWith(
      "切线斜率等于",
      "请围绕这段内容举一个具体、直观的例子。",
    );
  });

  it("4. Right bottom-bar mutual exclusion enforces <= 1 status layer even when checkpoint, visual state, and scroll-to-latest are all active", () => {
    const resolved = resolveCompanionFooterSlot({
      isScrolledAway: true,
      hasObservedVisual: true,
      showSectionEndCheckpoint: true,
      showNoModelBanner: true,
      linkedSessionCount: 2,
    });
    expect(resolved.active).toBe("follow_bottom");
    expect(resolved.available).toHaveLength(5);

    publishObservedVisualState({
      visualId: "v1",
      title: "Lagrange",
      state: { a: 1, b: 4 },
      sessionKey: "sess-speed",
    });

    render(
      <CompanionFooterSlot
        sessionKey="sess-speed"
        isScrolledAway={true}
        isStreaming={false}
        onJumpToBottom={vi.fn()}
        showSectionEndCheckpoint={true}
        scopePageRange={{ pageFrom: 1, pageTo: 3 }}
        onStartCheckpointDrill={vi.fn()}
        onDismissCheckpoint={vi.fn()}
        showNoModelBanner={true}
        onConnectApiKey={vi.fn()}
        onConnectLocal={vi.fn()}
        linkedSessionCount={2}
      />,
    );

    const slot = screen.getByTestId("companion-footer-exclusive-slot");
    expect(slot.getAttribute("data-slot-layer-count")).toBe("1");
    expect(slot.getAttribute("data-active-slot")).toBe("follow_bottom");
    // Must NOT stack checkpoint or visual state simultaneously
    expect(screen.queryByTestId("reading-section-end-checkpoint")).toBeNull();
    expect(screen.queryByTestId("observed-visual-state-chip")).toBeNull();

    // Cycling swaps to next active bar while still rendering strictly 1 layer
    fireEvent.click(screen.getByTestId("companion-footer-slot-cycle"));
    expect(slot.getAttribute("data-active-slot")).toBe("observed_visual");
    expect(screen.getByTestId("observed-visual-state-chip")).toBeTruthy();
    expect(screen.queryByTestId("reading-section-end-checkpoint")).toBeNull();

    fireEvent.click(screen.getByTestId("companion-footer-slot-cycle"));
    expect(slot.getAttribute("data-active-slot")).toBe("section_checkpoint");
    expect(screen.getByTestId("reading-section-end-checkpoint")).toBeTruthy();
    expect(screen.queryByTestId("observed-visual-state-chip")).toBeNull();
  });

  it("5. Top bar high-frequency tools show restrained 2-char short labels with narrow-screen graceful degradation", () => {
    render(
      <div>
        <ChromeToolButton
          icon={PanelLeftOpen}
          label="展开目录"
          shortLabel="大纲"
          testId="btn-outline"
          onClick={vi.fn()}
        />
        <HeaderButton
          icon={Network}
          label="全景知识挂图"
          shortLabel="挂图"
          testId="btn-sheet"
          onClick={vi.fn()}
        />
      </div>,
    );

    const outlineBtn = screen.getByTestId("btn-outline");
    const sheetBtn = screen.getByTestId("btn-sheet");
    expect(outlineBtn).toHaveAccessibleName("大纲 · 展开目录");
    expect(sheetBtn).toHaveAccessibleName("全景知识挂图");
    expect(outlineBtn.textContent).toBe("大纲");
    expect(sheetBtn.textContent).toBe("挂图");
    expect(outlineBtn.querySelector("span")?.className).toContain("hidden");
    expect(outlineBtn.querySelector("span")?.className).toContain("lg:inline");
    expect(sheetBtn.querySelector("span")?.className).toContain("hidden");
    expect(sheetBtn.querySelector("span")?.className).toContain("lg:inline");
  });

  it("6. Cold-start 10-second Open Experience Chapters showcase 3 subjects and pre-seeded KaTeX hooks", async () => {
    vi.spyOn(exportApi, "getSamplePacksStatus").mockResolvedValue({
      packs: [],
      installed: [],
    });
    const installSpy = vi.spyOn(exportApi, "installSamplePack").mockResolvedValue({
      pack_id: "calculus_lagrange_mvt" as exportApi.SamplePackId,
      title: "【体验章节】高等数学 · 拉格朗日中值定理",
      material_id: "mat_mvt",
      workspace_id: "ws_mvt",
      question_count: 3,
      read_href: "/learning/reading/ws_mvt?material=mat_mvt&unit=1",
      practice_href: "/learning/practice?autostart=daily&limit=3",
    });

    render(<QuickstartSamplePackCard variant="cockpit" showPickerWhenEmpty />);

    expect(await screen.findByTestId("quickstart-experience-chapters")).toBeTruthy();
    expect(screen.getByTestId("quickstart-exp-card-calculus_lagrange_mvt").textContent).toContain("拉格朗日中值定理");
    expect(screen.getByTestId("quickstart-exp-card-linalg_eigen_diag").textContent).toContain("特征值与对角化");
    expect(screen.getByTestId("quickstart-exp-card-prob_clt").textContent).toContain("中心极限定理");

    fireEvent.click(screen.getByTestId("quickstart-exp-launch-calculus_lagrange_mvt"));
    await waitFor(() =>
      expect(installSpy).toHaveBeenCalledWith("calculus_lagrange_mvt", "zh", expect.any(String)),
    );

    cleanup();

    // Experience chapter pre-seeded hooks render KaTeX without raw `$` and fire 1-click hook callback
    const onTriggerHook = vi.fn();
    render(
      <ExperienceQuickHooksCard
        kind="linalg_eigen"
        onTriggerHook={onTriggerHook}
      />,
    );
    const hooksCard = screen.getByTestId("experience-quick-hooks-linalg_eigen");
    expect(hooksCard.textContent).not.toContain("$");
    expect(hooksCard.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    fireEvent.click(screen.getByTestId("experience-hook-btn-eigen-det"));
    expect(onTriggerHook).toHaveBeenCalledTimes(1);
    expect(onTriggerHook.mock.calls[0][0].locator).toBe(2);

    cleanup();

    // SampleExperienceShowcase supports experience chapter kinds cleanly
    const onJump = vi.fn();
    render(
      <SampleExperienceShowcase
        kind="calculus_mvt"
        currentPage={1}
        unitCount={3}
        onJumpToLocator={onJump}
        onTriggerHook={onTriggerHook}
      />,
    );
    expect(screen.getByTestId("experience-quick-hooks-calculus_mvt")).toBeTruthy();
    expect(screen.getByTestId("experience-hook-btn-mvt-hypotheses").textContent).toContain(
      "为什么中值定理切线一定平行于两端割线？",
    );
    act(() => {
      fireEvent.click(screen.getByTestId("experience-hook-btn-mvt-hypotheses"));
    });
    expect(onTriggerHook).toHaveBeenCalledTimes(2);
  });

  it("7. Fast-ask local self-rating storage stays scoped per material", () => {
    browserStorage.writeRaw(
      "local",
      "dt.reading.fastSelfRatings.v1:mat-a",
      JSON.stringify({ "turn-1": "understood" }),
    );
    expect(readLocalSelfRatings("mat-a")).toEqual({ "turn-1": "understood" });
    expect(readLocalSelfRatings("mat-b")).toEqual({});
  });

  it.each([
    { partial: false, immediate: false },
    { partial: true, immediate: false },
    { partial: true, immediate: true },
  ])("retries a failed reading question with its original evidence (partial=$partial, immediate=$immediate)", async ({ partial, immediate }) => {
    const payloads: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((_url, init) => {
      payloads.push(JSON.parse(String(init?.body)));
      const body = payloads.length === 1
        ? 'event: meta\ndata: {"locator":3}\n\n' +
          (partial ? 'event: delta\ndata: {"text":"已有片段"}\n\n' : "") +
          'event: error\ndata: {"message":"等待超时"}\n\n'
        : 'event: done\ndata: {"answer":"恢复后的回答","prereq_concepts":[],"status":"ok"}\n\n';
      return Promise.resolve(new Response(body, { headers: { "Content-Type": "text/event-stream" } }));
    });
    function RetryHarness() {
      const api = useReadingFastAsk({
        materialId: "book-id", parentSessionId: "reading-session",
        language: "zh", sampleKind: null, fallbackErrorText: "出错了",
      });
      // An interaction may land after the DOM commit, before passive effects.
      const clicked = useRef(false);
      React.useLayoutEffect(() => {
        if (!immediate || clicked.current || api.turns[0]?.status !== "error") return;
        clicked.current = true;
        screen.getByTestId("fast-ask-retry").click();
      }, [api.turns]);
      return (
        <div>
          <button onClick={() => void api.submitFastAsk({
            question: "能确定中间值吗？", includeBook: false,
            contextExcerpt: "这次只使用选中的文字", locator: 7,
          })}>测试原题</button>
          <output data-testid="retry-count">{api.turns.length}</output>
          <FastAskThread
            turns={api.turns} onRetryTurn={api.retryFastAsk} onAskPrereq={vi.fn()}
            onUpgrade={vi.fn()} onRate={vi.fn()} onRephrase={vi.fn()}
            onCancel={api.cancelFastAsk} onClear={api.clearTurns}
          />
        </div>
      );
    }
    render(<RetryHarness />);
    fireEvent.click(screen.getByText("测试原题"));
    if (!immediate) {
      const retry = await screen.findByTestId("fast-ask-retry");
      expect(screen.queryByTestId("fast-ask-self-rating")).toBeNull();
      fireEvent.click(retry);
    }
    await screen.findByText("恢复后的回答");
    expect(payloads).toHaveLength(2);
    expect(payloads[1]).toEqual(payloads[0]);
    expect(payloads[1]).toMatchObject({ locator: null, material_id: null });
    expect(screen.getByTestId("retry-count").textContent).toBe(partial ? "2" : "1");
    if (partial) expect(screen.getByText("已有片段")).toBeTruthy();
    else expect(screen.queryByTestId("fast-ask-retry")).toBeNull();
    expect(screen.getAllByTestId("fast-ask-self-rating")).toHaveLength(1);
  });

  it("8. useReadingFastAsk streams SSE deltas, aborts cleanly on cancel/material-switch/gear-switch without race leaks", async () => {
    const encoder = new TextEncoder();
    let abortedSignals: AbortSignal[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation((_url, init) => {
      const signal = init?.signal as AbortSignal | undefined;
      if (signal) abortedSignals.push(signal);
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(
            encoder.encode(
              'event: meta\ndata: {"locator":2,"jump_anchor_id":null,"mode":"fast_intuition","analogy_applied":false}\n\n',
            ),
          );
          controller.enqueue(
            encoder.encode('event: delta\ndata: {"text":"直觉：闭区间连续锁定两端，"}\n\n'),
          );
          controller.enqueue(
            encoder.encode('event: delta\ndata: {"text":"内部光滑确保切线斜率 $f\'(\\\\xi)$ 存在。"}\n\n'),
          );
          controller.enqueue(
            encoder.encode(
              'event: done\ndata: {"answer":"直觉：闭区间连续锁定两端，内部光滑确保切线斜率 $f\'(\\\\xi)$ 存在。","prereq_concepts":[{"id":"p1","label":"罗尔定理","question":"罗尔定理是什么"}],"spoiler_guarded":false,"spoiler_notice":"","status":"ok","copyable_prompt":"","latency_ms":12,"source":"llm","jump_anchor_id":null,"core_memory_card_text":""}\n\n',
            ),
          );
          controller.close();
        },
      });
      return Promise.resolve(
        new Response(stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      );
    });

    function FastAskHookHarness({ materialId }: { materialId: string }) {
      const api = useReadingFastAsk({
        materialId,
        parentSessionId: "sess-1",
        language: "zh",
        sampleKind: null,
        fallbackErrorText: "err",
      });
      return (
        <div>
          <span data-testid="hook-gear">{api.gear}</span>
          <span data-testid="hook-turns-count">{api.turns.length}</span>
          <span data-testid="hook-answer">{api.turns[0]?.answer ?? ""}</span>
          <span data-testid="hook-locator">{api.turns[0]?.locator}</span>
          <button
            type="button"
            data-testid="hook-ask"
            onClick={() =>
              void api.submitFastAsk({
                question: "为什么第 2 页的例子在闭区间连续？",
                locator: 1,
              })
            }
          >
            ask
          </button>
          <button
            type="button"
            data-testid="hook-switch-deep"
            onClick={() => api.setGear("deep")}
          >
            deep
          </button>
        </div>
      );
    }

    const { rerender } = render(<FastAskHookHarness materialId="mat-1" />);
    fireEvent.click(screen.getByTestId("hook-ask"));
    await waitFor(() =>
      expect(screen.getByTestId("hook-answer").textContent).toContain("闭区间连续锁定两端"),
    );
    expect(screen.getByTestId("hook-turns-count").textContent).toBe("1");

    expect(screen.getByTestId("hook-locator").textContent).toBe("2");

    // Switching material clears prior material turns cleanly with zero cross-material bleed
    rerender(<FastAskHookHarness materialId="mat-2" />);
    await waitFor(() =>
      expect(screen.getByTestId("hook-turns-count").textContent).toBe("0"),
    );

    // Switching gear aborts an in-flight slow request
    abortedSignals = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          const sig = init?.signal as AbortSignal | undefined;
          if (sig) {
            abortedSignals.push(sig);
            sig.addEventListener("abort", () =>
              reject(new DOMException("Aborted", "AbortError")),
            );
          }
        }),
    );

    fireEvent.click(screen.getByTestId("hook-ask"));
    expect(abortedSignals).toHaveLength(1);
    expect(abortedSignals[0].aborted).toBe(false);

    fireEvent.click(screen.getByTestId("hook-switch-deep"));
    await waitFor(() => expect(abortedSignals[0].aborted).toBe(true));
  });

  it("9. Regression: capsule math normalizer handles \\(...\\), backticks, one-sided spaces, and bare Greek macros without leaking raw LaTeX", () => {
    const cases = [
      "导数斜率 \\(f'(\\xi)\\)",
      "特征值 `$ \\lambda $`",
      "斜率 $ f'(\\xi)$ 与 $g'(\\xi) $",
      "对角矩阵 \\Lambda 与实数集 \\mathbb{R}",
      "特征方程 \\[\\det(A-\\lambda I)=0\\]",
    ];
    for (const raw of cases) {
      const normalized = normalizeConceptCapsuleMath(raw);
      expect(normalized).not.toContain("\\(");
      expect(normalized).not.toContain("\\[");
      expect(normalized).not.toContain("`");
      const { container, unmount } = render(
        <FastAskThread
          turns={[
            {
              id: "t-math",
              question: "q",
              locator: 1,
              answer: "a",
              streaming: false,
              prereqConcepts: [{ id: "pm", label: raw, question: "q" }],
              status: "ok",
              selfRating: null,
            },
          ]}
          onAskPrereq={vi.fn()}
          onUpgrade={vi.fn()}
          onRate={vi.fn()}
          onRephrase={vi.fn()}
          onCancel={vi.fn()}
          onClear={vi.fn()}
        />,
      );
      const prereq = container.querySelector('[data-testid="fast-ask-prereq-pm"]');
      expect(prereq?.textContent).not.toContain("$");
      expect(prereq?.textContent).not.toContain("\\(");
      expect(prereq?.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
      unmount();
    }
  });

  it("10. Regression: AnswerSelectionFollowUpPopover ignores user messages, works on assistant messages, and dismisses on scroll", () => {
    const onFollowUp = vi.fn();
    function ScopedHarness() {
      const ref = useRef<HTMLDivElement | null>(null);
      return (
        <div>
          <div ref={ref} data-testid="scroll-host" data-chat-scroll-root="true">
            <div data-chat-message-role="user">
              <p data-testid="user-prose">用户自己问的问题文本</p>
            </div>
            <div data-chat-message-role="assistant">
              <p data-testid="assistant-prose">拉格朗日中值定理保证内部切线平行割线</p>
            </div>
          </div>
          <AnswerSelectionFollowUpPopover
            containerRef={ref}
            onSubmitFollowUp={onFollowUp}
          />
        </div>
      );
    }

    render(<ScopedHarness />);
    const selectNode = (el: HTMLElement) => {
      const range = document.createRange();
      range.setStart(el.firstChild!, 0);
      range.setEnd(el.firstChild!, 6);
      range.getBoundingClientRect = () => ({
        left: 200,
        top: 200,
        right: 300,
        bottom: 220,
        width: 100,
        height: 20,
        x: 200,
        y: 200,
        toJSON: () => ({}),
      });
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(range);
      fireEvent.mouseUp(el);
    };

    // Selecting user message MUST NOT open Entry #3 popover
    selectNode(screen.getByTestId("user-prose"));
    expect(screen.queryByTestId("answer-selection-followup-popover")).toBeNull();

    // Selecting ChatMessageList assistant message opens popover
    selectNode(screen.getByTestId("assistant-prose"));
    expect(screen.getByTestId("answer-selection-followup-popover")).toBeTruthy();

    // Scrolling the container dismisses the fixed popover cleanly
    fireEvent.scroll(screen.getByTestId("scroll-host"));
    expect(screen.queryByTestId("answer-selection-followup-popover")).toBeNull();
  });

  it("11. Regression: rateTurn toggle-off clears localStorage, trailing SSE error frame triggers onError, and cross-page amber pulse survives virtualized mount", async () => {
    const encoder = new TextEncoder();
    let callIdx = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(() => {
      callIdx += 1;
      const body =
        callIdx === 1
          ? 'event: done\ndata: {"answer":"回答1","prereq_concepts":[],"spoiler_guarded":false,"spoiler_notice":"","status":"ok","copyable_prompt":"","latency_ms":5,"source":"llm","jump_anchor_id":null,"core_memory_card_text":""}\n\n'
          : 'event: error\ndata: {"message":"上游流中断"}'; // deliberately no trailing \n\n
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(encoder.encode(body));
          controller.close();
        },
      });
      return Promise.resolve(
        new Response(stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      );
    });

    function RateAndErrorHarness() {
      const api = useReadingFastAsk({
        materialId: "mat-reg",
        parentSessionId: null,
        language: "zh",
        sampleKind: null,
        fallbackErrorText: "fallback-err",
      });
      return (
        <div>
          <span data-testid="reg-status-0">{api.turns[0]?.status ?? ""}</span>
          <span data-testid="reg-rating-0">{api.turns[0]?.selfRating ?? "none"}</span>
          <span data-testid="reg-status-1">{api.turns[1]?.status ?? ""}</span>
          <span data-testid="reg-err-1">{api.turns[1]?.errorMessage ?? ""}</span>
          <button
            type="button"
            data-testid="reg-ask"
            onClick={() => void api.submitFastAsk({ question: "测试", locator: 1 })}
          >
            ask
          </button>
          <button
            type="button"
            data-testid="reg-rate-understood"
            onClick={() => {
              if (api.turns[0]) api.rateTurn(api.turns[0].id, "understood");
            }}
          >
            rate
          </button>
        </div>
      );
    }

    render(<RateAndErrorHarness />);
    fireEvent.click(screen.getByTestId("reg-ask"));
    await waitFor(() => expect(screen.getByTestId("reg-status-0").textContent).toBe("ok"));

    // Toggle understood ON -> persisted
    fireEvent.click(screen.getByTestId("reg-rate-understood"));
    expect(screen.getByTestId("reg-rating-0").textContent).toBe("understood");
    expect(Object.values(readLocalSelfRatings("mat-reg"))).toEqual(["understood"]);

    // Toggle understood OFF -> MUST be removed from localStorage
    fireEvent.click(screen.getByTestId("reg-rate-understood"));
    expect(screen.getByTestId("reg-rating-0").textContent).toBe("none");
    expect(readLocalSelfRatings("mat-reg")).toEqual({});

    // Trailing SSE error frame without \n\n MUST trigger error status
    fireEvent.click(screen.getByTestId("reg-ask"));
    await waitFor(() => expect(screen.getByTestId("reg-status-1").textContent).toBe("error"));
    expect(screen.getByTestId("reg-err-1").textContent).toBe("上游流中断");

    cleanup();

    // Cross-page virtualized amber pulse: focusAmberAnchor BEFORE target PdfPage mounts
    const targetAnchor: AmberAnchorItem = {
      anchorId: "amber-cross-page",
      materialId: "mat-virt",
      locator: 3,
      rects: [[0.1, 0.2, 0.9, 0.3]],
      quote: "p3 quote",
      question: "p3 q",
      source: "hook",
      createdAt: Date.now(),
    };
    focusAmberAnchor(targetAnchor);

    function LateMountedPage3() {
      const { pulsingAnchorId } = usePageAmberAnchors("mat-virt", 3);
      return <span data-testid="late-pulse">{pulsingAnchorId ?? "none"}</span>;
    }

    render(<LateMountedPage3 />);
    expect(screen.getByTestId("late-pulse").textContent).toBe("amber-cross-page");
  });
});
