import type { ResponseData } from "@/shared/api/typed-client";

export const reviewedCard = {
  card_state: "review",
  difficulty: 5,
  ease: 2.5,
  effective_retention: 0.9,
  entry_id: 1,
  lapses: 0,
  last_review_at: 100,
  lucky_guess_clamped: false,
  mastered: false,
  review_count: 1,
  self_report: false,
  stability: 3,
  streak: 1,
  version: 2,
} satisfies Omit<ResponseData<"post", "/api/question-notebook/practice/questions/{entry_id}/review">,
  "due_at" | "is_mistake" | "correct" | "rating">;

export const reviewTotals = {
  reviewCount: 1, correctCount: 1, accuracyRate: 1, lapseCount: 0,
};

export const momentumTotals = {
  ...reviewTotals, gamificationDisabled: true, resolvedMistakes: 0,
};
