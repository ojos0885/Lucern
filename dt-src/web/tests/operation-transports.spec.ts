import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { runReadingExtension, submitReadingQuizAnswers } from "@/lib/reading-api";
import { startQuizJudge } from "@/lib/quiz-judge";
import { errorUsageReceipt, type OperationUsageReceipt } from "@/lib/operation-usage";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/lib/api", () => ({ apiFetch: api.fetch, apiUrl: (path: string) => path, wsUrl: (path: string) => path }));
const receipt: OperationUsageReceipt = { schema_version: 1, operation_id: "operation-transport", task_kind: "reading_quiz", status: "failed", session_id: "captured-session", call_details: [{ call_id: "attempt", requested_model: "request-id", provider: "fixture", status: "failed", estimated: true, total_tokens: 4 }] };
beforeEach(() => api.fetch.mockReset());
afterEach(() => vi.unstubAllGlobals());

it("keeps an HTTP failure receipt and sends the captured session unchanged", async () => {
  api.fetch.mockResolvedValueOnce(new Response(JSON.stringify({ detail: { message: "Synthetic provider failure", usage_receipt: receipt } }), { status: 502 }));
  let failure: unknown;
  try { await runReadingExtension("material", "quiz", "start", { locator: 4, session_id: "captured-session" }); } catch (error) { failure = error; }
  expect(failure).toBeInstanceOf(Error);
  expect((failure as Error).message).toBe("Synthetic provider failure");
  expect(errorUsageReceipt(failure)).toEqual(receipt);
  expect(JSON.parse(api.fetch.mock.calls[0][1].body).session_id).toBe("captured-session");
});

it("preserves answer-key and generation evidence without turning it into grading usage", async () => {
  api.fetch.mockResolvedValueOnce(new Response(JSON.stringify({ answers: [], grading_method: "stored_answer_key", generation_usage_receipts: [receipt] })));
  const value = await submitReadingQuizAnswers("material", { locator: 4, session_id: "captured-session", answers: [] });
  expect(value.grading_method).toBe("stored_answer_key");
  expect(value.generation_usage_receipts).toEqual([receipt]);
  expect(value).not.toHaveProperty("usage_receipt");
});

class FakeSocket {
  static latest: FakeSocket;
  onopen?: () => void;
  onmessage?: (event: { data: string }) => void;
  onerror?: () => void;
  onclose?: () => void;
  send = vi.fn();
  close = vi.fn();
  constructor() { FakeSocket.latest = this; }
  emit(value: unknown) { this.onmessage?.({ data: JSON.stringify(value) }); }
}

it.each(["done", "error"])("forwards explicit semantic review %s receipt exactly once", kind => {
  vi.stubGlobal("WebSocket", FakeSocket);
  const onDone = vi.fn(); const onError = vi.fn();
  startQuizJudge({ question: "Synthetic?", question_type: "short_answer", options: null, correct_answer: "Fixture", explanation: "", user_answer: "Fixture", user_answer_images: [], language: "en", session_id: "captured-session" }, { onDone, onError, onChunk: vi.fn() });
  const socket = FakeSocket.latest;
  socket.onopen?.();
  expect(JSON.parse(socket.send.mock.calls[0][0]).session_id).toBe("captured-session");
  expect(JSON.parse(socket.send.mock.calls[0][0])).not.toHaveProperty("turn_id");
  socket.emit({ type: "text", content: "Review prose." });
  const reviewReceipt = { ...receipt, task_kind: "quiz_semantic_grade", status: kind === "done" ? "completed" : "failed" };
  socket.emit({ type: kind, content: "Synthetic failure", usage_receipt: reviewReceipt });
  socket.emit({ type: kind, usage_receipt: reviewReceipt });
  if (kind === "done") {
    expect(onDone).toHaveBeenCalledExactlyOnceWith("Review prose.", reviewReceipt);
    expect(onError).not.toHaveBeenCalled();
  } else {
    expect(onError).toHaveBeenCalledExactlyOnceWith("Synthetic failure", reviewReceipt);
    expect(onDone).not.toHaveBeenCalled();
  }
});
