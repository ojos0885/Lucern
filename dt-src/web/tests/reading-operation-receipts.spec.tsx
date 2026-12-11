import { useState } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ReadingActionsProvider } from "@/components/reading/ReadingActionsProvider";
import { useReadingActions } from "@/components/reading/reading-actions-context";
import { ReadingActionCards } from "@/components/reading/workspace/ReadingActionCards";
import { ExtensionResult, ReadingExtensionBar } from "@/components/reading/ReadingExtensionBar";
import type { ReadingExtensionResult } from "@/lib/reading-api";
import type { OperationUsageReceipt } from "@/lib/operation-usage";

const mocks = vi.hoisted(() => ({ run: vi.fn(), submit: vi.fn(), stop: vi.fn() }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key, i18n: { language: "en" } }) }));
vi.mock("@/lib/auth", () => ({ fetchAuthStatus: vi.fn(async () => ({ enabled: false })) }));
vi.mock("@/lib/profile-api", () => ({ getOwnLearnerProfile: vi.fn() }));
vi.mock("@/components/reading/use-read-aloud-speech", () => ({ useReadAloudSpeech: () => ({ speak: vi.fn(), speaking: false, stop: mocks.stop }) }));
vi.mock("@/lib/reading-api", () => ({
  // Adult workspaces intentionally route built-in quiz through chat. A declared
  // synthetic plugin exercises the generic action-card host without undoing it.
  listReadingExtensions: vi.fn(async () => [
    { id: "quiz", name: "Quiz", actions: [{ id: "start", label: "Quiz me", requires: [] }] },
    { id: "fixture_quiz", name: "Synthetic extension", actions: [{ id: "start", label: "Synthetic extension quiz", requires: [] }] },
  ]),
  runReadingExtension: mocks.run, submitReadingQuizAnswers: mocks.submit,
}));

function receipt(session = "first-session", status = "completed"): OperationUsageReceipt {
  return { schema_version: 1, operation_id: `operation-${session}-${status}`, session_id: session, task_kind: "reading_quiz", status, call_details: [{ requested_model: "synthetic-request-model", provider: "synthetic-provider", status, total_tokens: 7, estimated: false }] };
}
function result(session = "first-session"): ReadingExtensionResult {
  return { type: "quiz", title: "Synthetic quiz", message: "", usage_receipt: receipt(session), payload: { questions: [{ id: "question-one", prompt: "Synthetic choice?", choices: ["First", "Second"], correct_choice_index: 1 }] } };
}
function Harness() {
  const actions = useReadingActions()!;
  const [count, setCount] = useState(0);
  return <>
    <button onClick={() => setCount(value => value + 1)}>Reader state {count}</button>
    {actions.actions[0] ? <button disabled={Boolean(actions.busyKey)} onClick={() => void actions.run(actions.actions[0])}>Run quiz</button> : null}
    <ReadingActionCards sessionId="wrong-render-session" onFollowUp={vi.fn()} />
  </>;
}
function workspace(session: string) {
  return <ReadingActionsProvider materialId="same-material" locator={4} sessionId={session}><Harness /></ReadingActionsProvider>;
}
beforeEach(() => {
  mocks.run.mockReset(); mocks.submit.mockReset(); mocks.stop.mockClear();
  HTMLElement.prototype.scrollIntoView = vi.fn();
});

it("captures session at start and discards a late result after same-material session switch without remounting the reader", async () => {
  let finish!: (value: ReadingExtensionResult) => void;
  mocks.run.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const view = render(workspace("first-session"));
  fireEvent.click(screen.getByRole("button", { name: "Reader state 0" }));
  fireEvent.click(await screen.findByRole("button", { name: "Run quiz" }));
  expect(mocks.run).toHaveBeenLastCalledWith("same-material", "fixture_quiz", "start", { locator: 4, selection: "", locale: "en", session_id: "first-session" });
  view.rerender(workspace("second-session"));
  expect(screen.getByRole("button", { name: "Reader state 1" })).toBeVisible();
  await act(async () => { finish(result("first-session")); });
  expect(screen.queryByText("Synthetic choice?")).toBeNull();
  mocks.run.mockResolvedValueOnce(result("second-session"));
  fireEvent.click(screen.getByRole("button", { name: "Run quiz" }));
  await screen.findByText("Synthetic choice?");
  mocks.submit.mockResolvedValueOnce({ answers: [{ question_id: "question-one", is_correct: true, result: "correct" }], grading_method: "stored_answer_key", generation_usage_receipts: [receipt("second-session")] });
  fireEvent.click(screen.getByRole("button", { name: "B. Second" }));
  await screen.findByText("Checked against the saved answer; no model was called for grading.");
  expect(mocks.submit.mock.calls[0][1].session_id).toBe("second-session");
  expect(mocks.submit.mock.calls[0][1].session_id).not.toBe("wrong-render-session");
});

it("retains failed action evidence when a manual retry starts a new operation", async () => {
  mocks.run.mockRejectedValueOnce(Object.assign(new Error("Synthetic failure"), { usageReceipt: receipt("first-session", "failed") }));
  render(workspace("first-session"));
  fireEvent.click(await screen.findByRole("button", { name: "Run quiz" }));
  await screen.findByText("Synthetic failure");
  fireEvent.click(screen.getByText("Model request details"));
  expect(screen.getByText("operation-first-session-failed")).toBeVisible();
  mocks.run.mockResolvedValueOnce(result());
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("Synthetic choice?");
  expect(screen.getByText("operation-first-session-failed")).toBeVisible();
  expect(document.querySelectorAll("[data-reading-action-card]")).toHaveLength(2);
});

it("isolates legacy toolbar requests and errors when the session changes", async () => {
  let reject!: (error: Error) => void;
  mocks.run.mockImplementationOnce(() => new Promise((_resolve, fail) => { reject = fail; }));
  const onError = vi.fn();
  const view = render(<ReadingExtensionBar materialId="same-material" locator={4} sessionId="first-session" onError={onError} />);
  fireEvent.click(await screen.findByRole("button", { name: "Quiz me" }));
  view.rerender(<ReadingExtensionBar materialId="same-material" locator={4} sessionId="second-session" onError={onError} />);
  await act(async () => { reject(new Error("Late first-session failure")); });
  expect(onError).not.toHaveBeenCalled();
  await waitFor(() => expect(screen.getByRole("button", { name: "Quiz me" })).not.toBeDisabled());
});

it("keeps old no-receipt quizzes usable and marks an absent grading method as unknown", async () => {
  const legacy = result(); delete legacy.usage_receipt;
  mocks.submit.mockResolvedValueOnce({ answers: [{ question_id: "question-one", is_correct: false, result: "incorrect" }] });
  render(<ExtensionResult result={legacy} materialId="same-material" locator={4} sessionId="captured-legacy-session" closeLabel="Close" onClose={vi.fn()} onError={vi.fn()} />);
  fireEvent.click(screen.getByText("Generation request details"));
  expect(screen.getByText("Request details were not recorded for this action.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "A. First" }));
  await screen.findByText("Grading method was not recorded.");
  expect(mocks.submit.mock.calls[0][1].session_id).toBe("captured-legacy-session");
});

it("clears only the toolbar failure on retry, preserving an unrelated reader notice with the same message", async () => {
  const onError = vi.fn();
  function ReaderNotice() {
    const [notice, setNotice] = useState("Provider timeout");
    return <>
      <p role="alert" data-testid="unrelated-reader-notice">{notice}</p>
      <ReadingExtensionBar materialId="same-material" locator={4} sessionId="first-session" onError={message => { onError(message); setNotice(message); }} />
    </>;
  }
  mocks.run.mockRejectedValueOnce(Object.assign(new Error("Provider timeout"), { usageReceipt: receipt("first-session", "failed") }));
  render(<ReaderNotice />);
  fireEvent.click(await screen.findByRole("button", { name: "Quiz me" }));
  await waitFor(() => expect(screen.getAllByText("Provider timeout")).toHaveLength(2));
  fireEvent.click(screen.getByText("Model request details"));
  expect(screen.getByText("operation-first-session-failed")).toBeVisible();
  mocks.run.mockResolvedValueOnce(result());
  fireEvent.click(screen.getByRole("button", { name: "Quiz me" }));
  await screen.findByText("Synthetic choice?");
  expect(screen.getAllByText("Provider timeout")).toHaveLength(1);
  expect(screen.getByTestId("unrelated-reader-notice")).toHaveTextContent("Provider timeout");
  expect(screen.queryByText("operation-first-session-failed")).toBeNull();
  expect(onError).not.toHaveBeenCalled();
});
