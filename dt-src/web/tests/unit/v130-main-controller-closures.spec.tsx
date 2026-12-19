import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { HomeWarmHero } from "@/components/learning/HomeWarmHero";
import { ReviewFeedback } from "@/components/learning/practice/session/ReviewFeedback";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("next/dynamic", () => ({
  default: (loader: () => Promise<unknown>) => {
    const loaderSrc = String(loader);
    if (loaderSrc.includes("ExamVariantPreviewCard")) {
      return function MockExamVariantPreviewCard(props: {
        topic?: string;
        discipline?: string;
        defaultExpanded?: boolean;
      }) {
        return (
          <div
            data-testid="mock-exam-variant-preview-card"
            data-topic={props.topic ?? ""}
            data-discipline={props.discipline ?? ""}
            data-expanded={String(Boolean(props.defaultExpanded))}
          />
        );
      };
    }
    return function MockDynamicStub() {
      return null;
    };
  },
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/components/learning/practice/IsomorphicTransferCard", () => ({
  IsomorphicTransferCard: () => <div data-testid="mock-isomorphic-transfer" />,
}));

vi.mock("@/components/learning/practice/TargetedMicroRemediationCard", () => ({
  TargetedMicroRemediationCard: () => null,
}));

vi.mock("@/components/learning/practice/WorkedExampleLadderCard", () => ({
  WorkedExampleLadderCard: () => null,
}));

function buildBaseReviewProps(
  overrides: Partial<React.ComponentProps<typeof ReviewFeedback>> = {},
): React.ComponentProps<typeof ReviewFeedback> {
  return {
    activeRemediation: "none",
    answer: "0.4",
    answerInputRef: { current: null },
    appealBusy: false,
    appealNote: "",
    appealOpen: false,
    appealReason: "other",
    appealSaved: null,
    assessmentModality: "stem_symbolic",
    busy: false,
    checkMisconception: null,
    checkModality: "stem_symbolic",
    checkPrereqRootCause: null,
    confidence: "certain",
    correct: true,
    entry: {
      id: 42,
      question_id: "q_42",
      question: "计算斜面滑块受力平衡时的静摩擦力",
      section_title: "斜面受力与摩擦临界",
      subject_id: "h_phys",
      knowledge_point_id: "h_phys.u02.t01.s1",
    } as React.ComponentProps<typeof ReviewFeedback>["entry"],
    error: "",
    handleSuspendLeech: vi.fn(),
    i18n: { language: "zh" } as React.ComponentProps<typeof ReviewFeedback>["i18n"],
    id: 42,
    ladderCleared: false,
    language: "zh",
    leechSuspending: false,
    multi: false,
    pyodideSandboxReport: null,
    question: null,
    reference: null,
    setActiveRemediation: vi.fn(),
    setAppealNote: vi.fn(),
    setAppealOpen: vi.fn(),
    setAppealReason: vi.fn(),
    setCorrect: vi.fn(),
    setLadderCleared: vi.fn(),
    setRevealed: vi.fn(),
    setTransferVerdict: vi.fn(),
    sourceMaterialHref: "",
    submitAppeal: vi.fn(),
    t: ((key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string"
        ? opts.defaultValue
        : key) as React.ComponentProps<typeof ReviewFeedback>["t"],
    workspaceId: "ws_test",
    ...overrides,
  };
}

describe("v1.3.0 Main Controller UI Closures", () => {
  it("renders Systematic Study vs Exam Cram split links inside HomeWarmHero without breaking legacy controls", () => {
    render(<HomeWarmHero />);

    expect(screen.getByTestId("home-hero-mode-guided_flexible")).toBeTruthy();
    expect(screen.getByTestId("home-hero-mode-direct_walkthrough")).toBeTruthy();
    expect(screen.getByTestId("home-hero-cheatsheet-btn")).toBeTruthy();

    const split = screen.getByTestId("home-hero-track-split");
    expect(split).toBeTruthy();

    const systematic = screen.getByTestId("home-hero-track-systematic");
    const cram = screen.getByTestId("home-hero-track-cram");
    expect(systematic.getAttribute("href")).toContain("/learning/mastery");
    expect(cram.getAttribute("href")).toContain("/learning/mastery?view=courses");
    expect(cram.getAttribute("href")).not.toBe("/learning/study");
  });

  it("mounts collapsed ExamVariantPreviewCard inside ReviewFeedback on genuine pass with inferred physics discipline", () => {
    render(<ReviewFeedback {...buildBaseReviewProps({ correct: true, confidence: "certain" })} />);

    expect(screen.getByTestId("review-exam-variant-preview")).toBeTruthy();
    const card = screen.getByTestId("mock-exam-variant-preview-card");
    expect(card.getAttribute("data-discipline")).toBe("physics");
    expect(card.getAttribute("data-topic")).toBe("斜面受力与摩擦临界");
    expect(card.getAttribute("data-expanded")).toBe("false");
  });

  it("does NOT mount ExamVariantPreviewCard on wrong answer or lucky guess", () => {
    const { rerender } = render(
      <ReviewFeedback {...buildBaseReviewProps({ correct: false, confidence: "certain" })} />,
    );
    expect(screen.queryByTestId("review-exam-variant-preview")).toBeNull();

    rerender(
      <ReviewFeedback {...buildBaseReviewProps({ correct: true, confidence: "guess" })} />,
    );
    expect(screen.queryByTestId("review-exam-variant-preview")).toBeNull();
    expect(screen.getByTestId("mock-isomorphic-transfer")).toBeTruthy();
  });
});
