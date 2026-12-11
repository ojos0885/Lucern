import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const mockGetPracticeQuestion = vi.fn();
const mockCheckPracticeAnswer = vi.fn();
const mockSavePracticeReview = vi.fn();
const mockUndoPracticeReview = vi.fn();
const mockSuspendPracticeCard = vi.fn();
const mockGetPracticeReference = vi.fn();
const mockStartEncodingLadder = vi.fn();

vi.mock("next/link", () => ({
  default: ({ children, href, ...rest }: { children: React.ReactNode; href: string }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("next/dynamic", () => ({
  default:
    () =>
    ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/lib/feedback-experience", () => ({
  useFeedbackPrefs: () => ({ mode: "minimal", soundEnabled: false, partnerId: "linyu" }),
}));

vi.mock("@/lib/feedback-sound", () => ({
  playFeedbackTone: vi.fn(),
  playSubtleFoley: vi.fn(),
}));

vi.mock("@/lib/desktop-bridge", () => ({
  setDesktopTaskbarProgress: vi.fn(),
}));


vi.mock("@/hooks/useAnswerDraft", () => ({
  useAnswerDraft: () => ({
    controller: { update: vi.fn(), complete: vi.fn() },
    state: { phase: "idle" },
  }),
}));

vi.mock("@/components/learning/practice/HintPanel", () => ({
  HintPanel: () => <div data-testid="hint-panel-mock" />,
}));

vi.mock("@/components/learning/practice/TargetedMicroRemediationCard", () => ({
  TargetedMicroRemediationCard: () => <div data-testid="micro-remediation-mounted" />,
}));

vi.mock("@/components/learning/practice/IsomorphicTransferCard", () => ({
  IsomorphicTransferCard: () => <div data-testid="isomorphic-transfer-mounted" />,
}));

vi.mock("@/lib/closed-loop-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/closed-loop-api")>()),
  startEncodingLadder: (...args: unknown[]) => mockStartEncodingLadder(...args),
}));

vi.mock("@/lib/practice-api", async (orig) => ({
  ...(await orig<typeof import("@/lib/practice-api")>()),
  getPracticeQuestion: (...args: unknown[]) => mockGetPracticeQuestion(...args),
  checkPracticeAnswer: (...args: unknown[]) => mockCheckPracticeAnswer(...args),
  savePracticeReview: (...args: unknown[]) => mockSavePracticeReview(...args),
  undoPracticeReview: (...args: unknown[]) => mockUndoPracticeReview(...args),
  suspendPracticeCard: (...args: unknown[]) => mockSuspendPracticeCard(...args),
  getPracticeReference: (...args: unknown[]) => mockGetPracticeReference(...args),
  getPracticeEvidence: vi.fn().mockResolvedValue(null),
  listPracticeAppeals: vi.fn().mockResolvedValue([]),
  getPracticeMomentum: vi.fn().mockResolvedValue({
    comboCount: 0,
    shieldAvailable: false,
    momentumTotal: 0,
    redeemedBounties: 0,
  }),
  getPracticeRoundRecap: vi.fn().mockResolvedValue(null),
}));

import { initI18n } from "@/i18n/init";
import { PracticeSession } from "@/components/learning/practice/PracticeSession";

initI18n("en");

function makeMockQuestion(id: number, lapses = 0) {
  return {
    entry: {
      id,
      session_id: "s1",
      session_title: "微积分",
      turn_id: "",
      question_id: `q${id}`,
      difficulty: "medium",
      user_answer: "",
      source: "deep_question",
      material_id: "",
      material_title: "高等数学",
      section_id: "",
      section_title: "链式法则",
      knowledge_point_id: "链式法则求导",
      score_trend: "new",
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: "",
      created_at: 100,
      updated_at: 100,
      question: `题目 ${id}: 求 sin(3x) 的导数`,
      options: { A: "cos(3x)", B: "3cos(3x)" },
      correct_answer: "",
      explanation: "",
      question_type: "single_choice",
    },
    state: {
      version: 1,
      review_count: lapses > 0 ? lapses + 1 : 1,
      is_mistake: lapses > 0,
      lapses,
      due_at: 100,
    },
  };
}

describe("Round 72 Batch 2 & 3: zero-friction flow, 4-grade FSRS, cross-card Ctrl+Z, and tiered Leech scaffolding", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockStartEncodingLadder.mockResolvedValue({
      ladder_id: "lad_1",
      kc_label: "链式法则求导",
      stage: "completion",
      completion_prompt: "补全步骤：$f'(x) =$ ____",
      completion_hint: "乘以内层导数 3",
      self_explain_prompt: "为什么需要乘以 3？",
      independent_prompt: "独立求 sin(5x) 的导数",
      independent_hint: "",
      completion_passed: false,
      self_explain_passed: false,
      independent_passed: false,
      fallback_count: 0,
      completed: false,
    });
  });

  it("checks immediately without CBM block, renders inline explanation from /check, supports Hard/Easy, and rewinds via Ctrl+Z", async () => {
    mockGetPracticeQuestion.mockImplementation((id: number) => Promise.resolve(makeMockQuestion(id, 0)));
    mockCheckPracticeAnswer.mockResolvedValue({
      correct: true,
      correct_answer: "B",
      explanation: "外层求导乘以内层导数 3。",
    });
    mockSavePracticeReview.mockResolvedValue({
      due_at: 500000,
      interval_days: 6,
      correct: true,
      rating: "easy",
      is_mistake: false,
    });
    mockUndoPracticeReview.mockResolvedValue({ undone: true, restored: true });

    render(<PracticeSession ids={[1, 2]} onClose={vi.fn()} />);
    await screen.findByText(/题目 1/);

    // D1: Select B and immediately click Check answer without clicking any CBM button
    fireEvent.click(screen.getByRole("radio", { name: /B/ }));
    fireEvent.click(screen.getByRole("button", { name: "Check answer" }));

    // D2: Inline explanation renders immediately without calling /reference
    expect(await screen.findByText(/外层求导乘以内层导数 3/)).toBeInTheDocument();
    expect(mockGetPracticeReference).not.toHaveBeenCalled();

    // D2: Objective Hard / Easy controls are present; clicking Easy advances instantaneously to Question 2
    expect(screen.getByTestId("objective-rate-hard")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("objective-rate-easy"));
    await waitFor(() =>
      expect(mockSavePracticeReview).toHaveBeenCalledWith(
        1,
        expect.objectContaining({ rating: "easy", manual_rating: true }),
        undefined
      )
    );
    expect(await screen.findByText(/题目 2/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByTestId("cross-card-undo-bar")).toBeInTheDocument();

    // D2: Ctrl+Z rewinds across cards back to Question 1 with previous answer intact
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await waitFor(() => expect(mockUndoPracticeReview).toHaveBeenCalledWith(1, expect.any(String), undefined));
    expect(await screen.findByText(/题目 1/)).toBeInTheDocument();
  });

  it("shows 0-ms deterministic misconception bridge without auto-firing dual LLM cards on 1st miss (D3)", async () => {
    mockGetPracticeQuestion.mockResolvedValue(makeMockQuestion(10, 0));
    mockCheckPracticeAnswer.mockResolvedValue({
      correct: false,
      correct_answer: "B",
      explanation: "按链式法则需乘 3。",
      misconception: {
        code: "chain_rule_missing_inner",
        tag: "漏乘内层导数系数",
        reason: "只对外层求导漏了内层系数。",
        bridge: "补乘内层导数 $g'(x)=3$。",
      },
    });

    render(<PracticeSession ids={[10]} onClose={vi.fn()} />);
    await screen.findByText(/题目 10/);
    fireEvent.click(screen.getByRole("radio", { name: /A/ }));
    fireEvent.click(screen.getByRole("button", { name: "Check answer" }));

    expect(await screen.findByTestId("deterministic-misconception-bridge")).toHaveTextContent("漏乘内层导数系数");
    // Neither heavy LLM widget auto-mounts on routine 1st miss
    expect(screen.queryByTestId("micro-remediation-mounted")).not.toBeInTheDocument();
    expect(screen.queryByTestId("isomorphic-transfer-mounted")).not.toBeInTheDocument();
    expect(screen.queryByTestId("stubborn-stepdown-ladder")).not.toBeInTheDocument();

    // Discovery lab sidebar is collapsed by default
    const lab = screen.getByTestId("guided-discovery-lab") as HTMLDetailsElement;
    expect(lab.open).toBe(false);

    // Clicking on-demand AI breakdown opens ONLY that single focus tool
    fireEvent.click(screen.getByTestId("open-micro-remediation-btn"));
    expect(screen.getByTestId("micro-remediation-mounted")).toBeInTheDocument();
    expect(screen.queryByTestId("isomorphic-transfer-mounted")).not.toBeInTheDocument();
  });

  it("steps down into WorkedExampleLadder + Prerequisite Root-Cause on lapses>=2 and shows Leech Scalpel on lapses>=4 (D3)", async () => {
    mockGetPracticeQuestion.mockResolvedValue(makeMockQuestion(20, 4));
    mockCheckPracticeAnswer.mockResolvedValue({
      correct: false,
      correct_answer: "B",
      explanation: "请检查内层导数。",
      prerequisite_root_cause: {
        path_id: "path_calc",
        current_kp_id: "kp_chain",
        current_kp_name: "链式法则求导",
        prereq_kp_id: "kp_basic_deriv",
        prereq_kp_name: "基本初等函数导数",
        prereq_mastery: 0.35,
        lapses: 4,
        causal_bridge: "前置基础掌握度仅 35%，建议先补牢前置。",
        quick_drill_prompt: "补根",
      },
    });
    mockSuspendPracticeCard.mockResolvedValue({ entry_id: 20, suspended: true });

    render(<PracticeSession ids={[20]} onClose={vi.fn()} />);
    await screen.findByText(/题目 20/);
    expect(screen.getByRole("button", { name: "Check answer" })).toBeEnabled();

    fireEvent.click(screen.getByRole("radio", { name: /A/ }));
    fireEvent.click(screen.getByRole("button", { name: "Check answer" }));

    expect(await screen.findByTestId("prereq-root-cause-banner")).toHaveTextContent("基本初等函数导数");
    expect(screen.getByTestId("stubborn-stepdown-ladder")).toBeInTheDocument();
    expect(screen.getByTestId("leech-scalpel-banner")).toBeInTheDocument();
    expect(screen.queryByTestId("isomorphic-transfer-mounted")).not.toBeInTheDocument();

    // 1-click suspend leech card removes it cleanly and advances
    fireEvent.click(screen.getByTestId("leech-suspend-btn"));
    await waitFor(() => expect(mockSuspendPracticeCard).toHaveBeenCalledWith(20, true, undefined));
    expect(await screen.findByText("Practice complete")).toBeInTheDocument();
  });
});
