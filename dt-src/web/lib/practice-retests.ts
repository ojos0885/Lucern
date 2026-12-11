import { nativeJson } from "@/lib/native-json";


export interface ClosedBookRetestItem {
  retest_id: string;
  entry_id: number;
  kc_id: string;
  question: string;
  hints_used: number;
  due_at: number;
  status: string;
  attempts: number;
}

export interface ClosedBookSubmitResponse {
  synergy_id: string;
  retest_id: string;
  is_correct: boolean;
  hints_used: number;
  closed_book_passed: boolean;
  mastery_unlocked: boolean;
  early_submission_blocked?: boolean;
  remaining_hours?: number;
  reason: string;
}

export function fetchClosedBookRetests(
  includeUpcoming = false,
  signal?: AbortSignal,
): Promise<{ synergy_id: string; count: number; retests: ClosedBookRetestItem[] }> {
  return nativeJson<{ synergy_id: string; count: number; retests: ClosedBookRetestItem[] }>(
    `/api/practice/closed-book/retests?include_upcoming=${includeUpcoming ? "true" : "false"}`,
    { method: "GET", signal },
  );
}

export function submitClosedBookRetest(payload: {
  retest_id: string;
  user_answer: string;
  hints_used?: number;
  derivation_steps?: string;
  language?: "zh" | "en";
}): Promise<ClosedBookSubmitResponse> {
  return nativeJson<ClosedBookSubmitResponse>("/api/practice/closed-book/submit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ hints_used: 0, ...payload }),
  });
}
