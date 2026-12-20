import { momentumTotals } from "./fixtures/practice-records";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TurnPostActionBar } from "@/features/chat/messages/TurnPostActionBar";
import { LearningCockpitHero } from "@/components/learning/LearningCockpitHero";
import { initI18n } from "@/i18n/init";
import type { LearningSources } from "@/lib/learning-dashboard";
import * as practiceApi from "@/lib/practice-api";


vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ learningPolicy: null }),
}));

vi.mock("@/hooks/useModules", () => ({
  useModules: () => ({ available: () => true }),
}));

vi.mock("@/lib/task-board-store", () => ({
  useTaskBoard: () => ({
    board: { cards: [], colors: {}, session_links: [], revision: 1 },
    error: false,
  }),
}));

vi.mock("@/lib/task-board-api", () => ({
  updateTaskCard: vi.fn(),
}));

vi.mock("@/lib/use-animated-number", () => ({
  useAnimatedNumber: (val: number) => val,
}));

const loadStats = vi.hoisted(() => vi.fn());
const loadQueue = vi.hoisted(() => vi.fn());
vi.mock("@/lib/closed-loop-api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/closed-loop-api")>(),
  fetchClosedLoopStats: loadStats,
}));
vi.mock("@/lib/practice-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/practice-api")>();
  return {
    ...actual,
    getUnifiedTodayQueue: loadQueue,
    getPracticeMomentum: vi.fn(),
    recordLearningXpEvent: vi.fn(),
  };
});

const EMPTY_SOURCES: LearningSources = {
  books: [],
  mastery: [],
  reading: [],
  watching: [],
  practice: [],
};

const SUBSTANTIVE_PROSE =
  "Conditional probability narrows the sample space to events where A has already occurred. " +
  "By dividing the joint probability P(AB) by P(A), we re-normalize the remaining outcome weights so they sum to one cleanly.";

describe("Round 51 Gemini Learning alignment", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    localStorage.clear();
    await initI18n("en");
    loadStats.mockResolvedValue({ due_mistakes_count: 0 });
    loadQueue.mockResolvedValue({ total_due: 0, breakdown: {} });
    vi.mocked(practiceApi.getPracticeMomentum).mockResolvedValue({ ...momentumTotals,
      comboCount: 0,
      shieldAvailable: false,
      momentumTotal: 0,
      redeemedBounties: 0,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("renders LearnLM guided follow-up chips on substantial answers and dispatches Socratic prompts", () => {
    const onSend = vi.fn();
    render(<TurnPostActionBar isLastAssistant assistantAnswer={SUBSTANTIVE_PROSE} language="en" onSendFollowup={onSend} />);

    const bar = screen.getByTestId("guided-followup-bar");
    expect(bar).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Explain more simply" }));
    fireEvent.click(screen.getByRole("button", { name: "Go deeper" }));
    expect(screen.getByTestId("turn-micro-check-trigger")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Quick check" })).toBeNull();

    expect(onSend).toHaveBeenCalledTimes(2);
    expect(onSend.mock.calls[0][0]).toMatch(/simpler|analogy/i);
    expect(onSend.mock.calls[1][0]).toMatch(/deeper|mechanism/i);
  });

  it("keeps brief or hint-only answers quiet without muting the next normal turn", () => {
    const props = { isLastAssistant: true, onSendFollowup: vi.fn(), assistantAnswer: SUBSTANTIVE_PROSE };
    const { rerender } = render(
      <TurnPostActionBar {...props} turnPedagogyMeta={{ stage: "coach", suppress_followup_suggestions: true }} />,
    );
    expect(document.querySelector("[data-study-actions]")).toBeNull();
    expect(props.onSendFollowup).not.toHaveBeenCalled();
    rerender(<TurnPostActionBar {...props} turnPedagogyMeta={{ stage: "direct" }} />);
    expect(screen.getByTestId("turn-post-action-bar")).toBeVisible();
  });

  it("keeps historical study actions in a single keyboard-accessible overflow", () => {
    render(<TurnPostActionBar assistantAnswer={SUBSTANTIVE_PROSE} isLastAssistant={false} onSendFollowup={vi.fn()} />);
    expect(screen.getByTestId("turn-post-action-bar").querySelectorAll("button")).toHaveLength(1);
    const more = screen.getByTestId("turn-pedagogy-more-btn");
    fireEvent.click(more);
    expect(screen.getByTestId("turn-micro-check-trigger")).toHaveFocus();
    expect(screen.getByTestId("worked-example-ladder-trigger")).toBeVisible();
    expect(screen.getByTestId("capture-turn-mistake-btn")).toBeVisible();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(more).toHaveFocus();
  });

  it("suppresses TurnPostActionBar on short replies or structured choice prompts to avoid duplication", () => {
    const onSend = vi.fn();
    const { rerender } = render(
      <TurnPostActionBar isLastAssistant assistantAnswer="Sure, let's check." language="en" onSendFollowup={onSend} />,
    );
    expect(screen.queryByTestId("guided-followup-bar")).toBeNull();

    const choiceContent =
      `${SUBSTANTIVE_PROSE}\n\nWhich step should we verify next?\nA. Check boundary P(A) > 0\nB. Test Bayes inversion`;
    rerender(<TurnPostActionBar isLastAssistant assistantAnswer={choiceContent} language="en" onSendFollowup={onSend} />);
    expect(screen.queryByTestId("guided-followup-bar")).toBeNull();
  });

  it("P1-13 never declares an unavailable queue cleared and retries in place", async () => {
    loadQueue.mockRejectedValueOnce(new Error("offline"));
    render(<LearningCockpitHero sources={EMPTY_SOURCES} />);
    expect(await screen.findByText("Some tasks could not be loaded.")).toBeVisible();
    expect(screen.queryByText("All caught up for now")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("All caught up for now")).toBeVisible();
  });

  it("keeps the resume and review cards visible without the retired momentum strip", async () => {
    localStorage.setItem("dt_study_style", "partner");
    render(<LearningCockpitHero sources={EMPTY_SOURCES} />);

    const continueHeading = screen.getByText("Continue learning");
    const attentionHeading = screen.getByText("Today's focus");

    expect(
      Boolean(
        continueHeading.compareDocumentPosition(attentionHeading) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ),
    ).toBe(true);
    expect(screen.queryByText(/Combo 0/)).toBeNull();
    expect(screen.queryByText("Shield charging")).toBeNull();
    expect(screen.queryByTestId("cockpit-xp-toggle")).toBeNull();
    expect(screen.queryByTestId("cockpit-momentum-strip")).toBeNull();
    expect(screen.queryByText("All caught up for now")).not.toBeInTheDocument();
    expect(await screen.findByText("All caught up for now")).toBeInTheDocument();
  });
});
