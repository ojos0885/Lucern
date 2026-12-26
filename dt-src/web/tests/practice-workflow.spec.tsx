import { reviewedCard } from "./fixtures/practice-records";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { PracticeSession } from "@/components/learning/practice/PracticeSession";
import { PracticeImport } from "@/components/learning/practice/PracticeImport";
import { initI18n } from "@/i18n/init";
import * as api from "@/lib/practice-api";
import { gradeSubjectiveSubmission } from "@/lib/closed-loop-api";

vi.mock("next/dynamic", () => ({
  default:
    () =>
    ({ content }: { content: string }) => <div>{content}</div>,
}));
vi.mock("@/lib/practice-api", async importOriginal => ({
  ...(await importOriginal<typeof api>()),
  getPracticeQuestion: vi.fn(),
  checkPracticeAnswer: vi.fn(),
  savePracticeReview: vi.fn(),
  undoPracticeReview: vi.fn(),
  appealPracticeReview: vi.fn(),
  listPracticeAppeals: vi.fn(),
  // The reference answer is no longer part of the question payload: the session
  // asks for it only after the learner submits, so it needs its own stub next to
  // the rest of the practice transport.
  getPracticeReference: vi.fn(),
  getPracticeEvidence: vi.fn(),
  getPracticeHintState: vi.fn(),
  previewPracticeImport: vi.fn(),
  commitPracticeImport: vi.fn(),
  downloadPracticeTemplate: vi.fn(),
}));
vi.mock("@/lib/closed-loop-api", async importOriginal => ({
  ...(await importOriginal<typeof import("@/lib/closed-loop-api")>()),
  gradeSubjectiveSubmission: vi.fn(),
}));
initI18n("en");
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.getPracticeHintState).mockResolvedValue({hint_level_used: 0, hint_used_at: null, answer_revealed: false, answer_revealed_at: null, requests: 0, hints: {}});
  vi.mocked(api.getPracticeQuestion).mockResolvedValue({
    entry: {
      id: 8,
      session_id: "lesson",
      session_title: "Lesson",
      turn_id: "",
      question_id: "q1",
      difficulty: "",
      user_answer: "",
      source: "deep_question",
      material_id: "",
      material_title: "",
      section_id: "",
      section_title: "",
      score_trend: "new",
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: "",
      created_at: 100,
      updated_at: 100,
      question: "Which ocean?",
      options: { A: "Pacific", B: "Atlantic" },
      question_type: "single_choice",
    },
    state: { version: 2, review_count: 1, is_mistake: true, due_at: 100 },
  });
  vi.mocked(api.checkPracticeAnswer).mockResolvedValue({ correct: true });
  vi.mocked(api.savePracticeReview).mockResolvedValue({ ...reviewedCard,
    due_at: 200000,
    is_mistake: true,
    correct: true,
    rating: "good",
  });
  vi.mocked(api.listPracticeAppeals).mockResolvedValue([]);
  // The reference comes from the separately revealed graded record.
  vi.mocked(api.getPracticeReference).mockResolvedValue({
    correct_answer: "B",
    explanation: "Reference explanation",
  });
  vi.mocked(api.getPracticeEvidence).mockResolvedValue({
    entry_id: 8,
    state: "unattempted",
    explanation_question: false,
    question_type: "single_choice",
    attempts: 0,
    hint_level_used: 0,
    answer_revealed: false,
    correct: null,
    rating: null,
    reviewed_at: null,
    self_marked_mastered: false,
    marked_at: null,
  });
  vi.mocked(api.undoPracticeReview).mockResolvedValue({
    undone: true,
    entry_id: 8,
    restored: true,
    due_at: 100,
    review_count: 0,
  });
  vi.mocked(api.appealPracticeReview).mockResolvedValue({
    id: "a1",
    entry_id: 8,
    reason: "calculation_error",
    note: "",
    original_answer: "B",
    original_rating: "",
    original_correct: true,
    status: "open",
    created_at: 100,
    resolved_at: null,
  });
});

it("hides reference answers, waits for the server, and only counts saved reviews", async () => {
  let finish!: (value: Awaited<ReturnType<typeof api.savePracticeReview>>) => void;
  vi.mocked(api.savePracticeReview).mockImplementation(
    () =>
      new Promise(resolve => {
        finish = resolve;
      }),
  );
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  await screen.findByText("Which ocean?");
  expect(screen.queryByText("Reference explanation")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "B Atlantic" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  await screen.findByText("Correct");
  expect(api.getPracticeReference).not.toHaveBeenCalled();
  expect(screen.queryByText("Reference explanation")).not.toBeInTheDocument();
  expect(api.checkPracticeAnswer).toHaveBeenCalledWith(8, "B", undefined);
  fireEvent.click(screen.getByRole("button", { name: "Mastered · Next question" }));
  expect(screen.queryByText("Practice complete")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Mastered · Next question" })).toBeDisabled();
  await act(async () =>
    finish({ ...reviewedCard, due_at: 200000, is_mistake: true, correct: true, rating: "good" }),
  );
  // Round 72 D2: rating advances instantaneously (0ms) while keeping the cross-card Undo bar visible
  expect(await screen.findByText("Practice complete")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Undo this review" })).toBeInTheDocument();
  expect(api.savePracticeReview).toHaveBeenCalledWith(
    8,
    expect.objectContaining({ version: 2, answer: "B", rating: "good" }),
    undefined,
  );
});

it("confirms a focused drill without claiming a regular schedule update", async () => {
  render(<PracticeSession ids={[8]} cramOnly onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "B Atlantic" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mastered · Next question" }));
  await screen.findByText("Practice complete");
  expect(api.savePracticeReview).toHaveBeenCalledWith(
    8,
    expect.objectContaining({ cram_only: true, rating: "good" }),
    undefined,
  );
  expect(screen.getByText("Ratings saved: 1")).toBeInTheDocument();
  expect(screen.getByText(/Your regular review schedule is unchanged/)).toBeInTheDocument();
  expect(screen.queryByText(/Next review:|dates have been updated/)).not.toBeInTheDocument();
});

it("does not claim any schedule changes after skipping the entire session", async () => {
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Skip for now" }));
  await screen.findByText("Practice complete");
  expect(api.savePracticeReview).not.toHaveBeenCalled();
  expect(screen.getByText("Ratings saved: 0")).toBeInTheDocument();
  expect(screen.getByText("Skipped: 1")).toBeInTheDocument();
  expect(screen.queryByText(/Next review:|dates have been updated/)).not.toBeInTheDocument();
});

it("drops a date from the recap when the user undoes that rating and skips instead", async () => {
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
  await screen.findByText("Practice complete");
  expect(screen.getByText(/^Next review:/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Undo this review" }));
  await screen.findByText(/Review undone/);
  fireEvent.click(await screen.findByRole("button", { name: "Skip for now" }));
  await screen.findByText("Practice complete");
  expect(screen.queryByText(/^Next review:/)).not.toBeInTheDocument();
  expect(screen.getByText("Ratings saved: 0")).toBeInTheDocument();
});

it("keeps the other workspace's date when two cards share an ID", async () => {
  const earlier = 900000;
  vi.mocked(api.savePracticeReview).mockResolvedValueOnce({
    ...reviewedCard, due_at: earlier, is_mistake: false, correct: true, rating: "good",
  });
  render(<PracticeSession questions={[
    { id: 8, content_workspace_id: "" }, { id: 8, content_workspace_id: "other" },
  ]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
  await waitFor(() => expect(api.getPracticeQuestion).toHaveBeenLastCalledWith(8, "other"));
  fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
  await screen.findByText("Practice complete");
  fireEvent.click(screen.getByRole("button", { name: "Undo this review" }));
  await screen.findByText(/Review undone/);
  fireEvent.click(await screen.findByRole("button", { name: "Skip for now" }));
  await screen.findByText("Practice complete");
  expect(screen.getByText("Ratings saved: 1")).toBeInTheDocument();
  expect(screen.getByText("Next review: " + new Date(earlier * 1000).toLocaleDateString())).toBeInTheDocument();
});

it("returns to the earlier date after undoing a second attempt on the same card", async () => {
  const earlier = 900000;
  vi.mocked(api.checkPracticeAnswer).mockResolvedValueOnce({ correct: false });
  vi.mocked(api.savePracticeReview).mockResolvedValueOnce({
    ...reviewedCard, due_at: earlier, is_mistake: true, correct: false, rating: "again",
  });
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "A Pacific" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "Practice again" }));
  await waitFor(() => expect(api.getPracticeQuestion).toHaveBeenCalledTimes(2));
  fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
  await screen.findByText("Practice complete");
  fireEvent.click(screen.getByRole("button", { name: "Undo this review" }));
  await screen.findByText(/Review undone/);
  fireEvent.click(await screen.findByRole("button", { name: "Skip for now" }));
  await screen.findByText("Practice complete");
  expect(screen.getByText("Ratings saved: 1")).toBeInTheDocument();
  expect(screen.getByText("Next review: " + new Date(earlier * 1000).toLocaleDateString())).toBeInTheDocument();
});

it("keeps a failed save retryable with the same submission ID", async () => {
  vi.mocked(api.savePracticeReview).mockRejectedValueOnce(new Error("Network interrupted"));
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "B Atlantic" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mastered · Next question" }));
  await screen.findByText("Network interrupted");
  expect(screen.queryByText("Practice complete")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Mastered · Next question" }));
  await screen.findByText("Practice complete");
  expect(vi.mocked(api.savePracticeReview).mock.calls[0]).toEqual(
    vi.mocked(api.savePracticeReview).mock.calls[1],
  );
});

it("does not allow a success rating when the server marked the answer wrong", async () => {
  vi.mocked(api.checkPracticeAnswer).mockResolvedValue({ correct: false });
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "A Pacific" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  await screen.findByText("Needs another try");
  expect(screen.queryByRole("button", { name: "Mastered · Next question" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Practice again" })).not.toBeDisabled();
});

it("requires reloading a stale question instead of retrying its old version", async () => {
  vi.mocked(api.savePracticeReview).mockRejectedValueOnce(
    new api.PracticeRequestError("Question changed", 409),
  );
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "B Atlantic" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mastered · Next question" }));
  fireEvent.click(await screen.findByRole("button", { name: "Reload question" }));
  await waitFor(() => expect(api.getPracticeQuestion).toHaveBeenCalledTimes(2));
  expect(screen.queryByText("Reference explanation")).not.toBeInTheDocument();
});

it("keeps forgotten questions in the round and removes only mastered questions", async () => {
  vi.mocked(api.checkPracticeAnswer).mockResolvedValueOnce({ correct: false });
  vi.mocked(api.savePracticeReview).mockResolvedValueOnce({ ...reviewedCard, due_at: 200, is_mistake: true, correct: false, rating: "again" });
  render(<PracticeSession questions={[{ id: 8, content_workspace_id: "source-a" }]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "A Pacific" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "Practice again" }));
  await waitFor(() => expect(api.getPracticeQuestion).toHaveBeenCalledTimes(2));
  expect(screen.getByText("1 remaining")).toBeInTheDocument();
  expect(screen.queryByText("Practice complete")).not.toBeInTheDocument();
  fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
  expect(await screen.findByText("Practice complete")).toBeInTheDocument();
  expect(screen.getByText("Ratings saved: 2")).toBeInTheDocument();
  expect(api.savePracticeReview).toHaveBeenLastCalledWith(8, expect.objectContaining({ self_report: true, rating: "good" }), "source-a");
  expect(screen.getByText("0 remaining")).toBeInTheDocument();
});

it("loads and saves equal question IDs in their own workspaces", async () => {
  render(<PracticeSession questions={[{ id: 8, content_workspace_id: "" }, { id: 8, content_workspace_id: "other" }]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
  await waitFor(() => expect(api.getPracticeQuestion).toHaveBeenLastCalledWith(8, "other"));
  fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
  await screen.findByText("Practice complete");
  expect(vi.mocked(api.savePracticeReview).mock.calls.map(call => call[2])).toEqual(["", "other"]);
});

it("undoes the recorded attempt and reopens the question with the same answer", async () => {
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "B Atlantic" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mastered · Next question" }));
  fireEvent.click(await screen.findByRole("button", { name: "Undo this review" }));
  expect(await screen.findByText(/Review undone/)).toBeInTheDocument();
  expect(api.undoPracticeReview).toHaveBeenCalledWith(
    8,
    expect.any(String),
    undefined,
  );
  // The question reopens instead of staying on Practice complete, and the answer survives.
  await waitFor(() => expect(api.getPracticeQuestion).toHaveBeenCalledTimes(2));
  expect(screen.queryByText("Practice complete")).not.toBeInTheDocument();
  expect(await screen.findByRole("radio", { name: "B Atlantic" })).toBeChecked();
});

it("records an appeal without replacing the verdict", async () => {
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "B Atlantic" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "I think this was graded wrong" }));
  fireEvent.click(screen.getByRole("button", { name: "Submit appeal" }));
  expect(
    await screen.findByText(/Appeal saved — the original answer and verdict are kept/),
  ).toBeInTheDocument();
  expect(api.appealPracticeReview).toHaveBeenCalledWith(
    8,
    expect.objectContaining({ reason: "calculation_error", answer: "B" }),
    undefined,
  );
  // The verdict the learner disputed is still on screen.
  expect(screen.getByText("Correct")).toBeInTheDocument();
});

it("previews import errors without committing any rows", async () => {
  vi.mocked(api.previewPracticeImport).mockResolvedValue({
    token: null,
    total: 2,
    valid: 1,
    errors: [{ row: 3, message: "Answer is required" }],
    samples: [],
  });
  render(<PracticeImport onClose={vi.fn()} onImported={vi.fn()} initialTarget="bank" />);
  fireEvent.change(screen.getByLabelText(/Choose a question file/), {
    target: { files: [new File(["q,a"], "questions.csv")] },
  });
  expect(await screen.findByText(/Answer is required/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Confirm import" })).toBeDisabled();
  expect(api.commitPracticeImport).not.toHaveBeenCalled();
});

it("shows APKG omissions and requires fresh consent for every partial preview", async () => {
  vi.mocked(api.previewPracticeImport).mockResolvedValue({
    token: "a".repeat(32),
    total: 503,
    source_total: 503,
    valid: 501,
    omitted_count: 2,
    match_only_count: 1,
    revlog_omitted_count: 3,
    truncated: true,
    warnings: ["Split the deck before importing."],
    errors: [],
    samples: [],
  });
  render(<PracticeImport onClose={vi.fn()} onImported={vi.fn()} initialTarget="bank" />);
  const select = () => fireEvent.change(screen.getByLabelText(/Choose a question file/), {
    target: { files: [new File(["deck"], "questions.apkg")] },
  });
  select();
  const alert = await screen.findByRole("alert");
  expect(screen.getByText(/500 new questions/)).toBeInTheDocument();
  expect(alert).toHaveTextContent("503 notes, 2 were omitted and 1 matched existing cards");
  expect(alert).toHaveTextContent("3 reviews were omitted");
  expect(alert).toHaveTextContent("Split the deck before importing.");
  const button = screen.getByRole("button", { name: "Confirm import" });
  expect(button).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: /import is incomplete/ }));
  expect(button).toBeEnabled();
  select();
  expect(await screen.findByRole("button", { name: "Confirm import" })).toBeDisabled();
  expect(api.commitPracticeImport).not.toHaveBeenCalled();
});

it("keeps a successful preview available when import saving fails", async () => {
  vi.mocked(api.previewPracticeImport).mockResolvedValue({
    token: "a".repeat(32),
    total: 1,
    valid: 1,
    errors: [],
    samples: [],
  });
  vi.mocked(api.commitPracticeImport)
    .mockRejectedValueOnce(new Error("Save unavailable"))
    .mockResolvedValueOnce({ created: 1, duplicates: 0 });
  const onImported = vi.fn();
  render(<PracticeImport onClose={vi.fn()} onImported={onImported} initialTarget="mistakes" />);
  fireEvent.change(screen.getByLabelText(/Choose a question file/), {
    target: { files: [new File(["q,a"], "questions.csv")] },
  });
  fireEvent.click(await screen.findByRole("button", { name: "Confirm import" }));
  await screen.findByText("Save unavailable");
  expect(onImported).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Confirm import" }));
  await waitFor(() => expect(onImported).toHaveBeenCalledOnce());
  expect(api.previewPracticeImport).toHaveBeenCalledWith(expect.any(File), "mistakes", "");
});

it("requests post-attempt flip reference without poisoning pre-answer reveal when check omits inline explanation", async () => {
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "B Atlantic" }));
  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  const reveal = await screen.findByRole("button", { name: "View reference answer" });
  expect(api.getPracticeReference).not.toHaveBeenCalled();
  fireEvent.click(reveal);
  await screen.findByText("Reference explanation");
  expect(api.getPracticeReference).toHaveBeenCalledExactlyOnceWith(8, undefined, "post_attempt_flip");
});

it("supports number keyboard selection and Orbit source recall strip (F2-9)", async () => {
  vi.mocked(api.getPracticeQuestion).mockResolvedValueOnce({
    entry: {
      id: 8,
      session_id: "lesson",
      session_title: "Lecture 2",
      turn_id: "",
      question_id: "q1",
      difficulty: "",
      user_answer: "",
      source: "deep_question",
      material_id: "mat-1",
      material_title: "Linear Algebra",
      section_id: "sec-1",
      section_title: "Eigenvalues",
      score_trend: "new",
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: "",
      created_at: 100,
      updated_at: 100,
      question: "Which ocean?",
      options: { A: "Pacific", B: "Atlantic" },
      question_type: "single_choice",
    },
    state: { version: 2, review_count: 1, is_mistake: true, due_at: 100 },
  });
  const { container } = render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  const radioB = await screen.findByRole("radio", { name: "B Atlantic" });
  expect(container.querySelector("[data-practice-stage='draft']")).toBeInTheDocument();
  expect(container.querySelector("[data-practice-source-context='true']")).toHaveTextContent("Linear Algebra");
  fireEvent.keyDown(window, { key: "2" });
  expect(radioB).toBeChecked();
});

it.each(["button", "Enter", "Ctrl+Enter"])("persists a timed exam answer via %s and drills exam misses", async (trigger) => {
  vi.mocked(api.getPracticeQuestion).mockResolvedValue({
    entry: {
      id: 8,
      session_id: "lesson",
      session_title: "Lecture 2",
      turn_id: "",
      question_id: "q1",
      difficulty: "",
      user_answer: "",
      source: "deep_question",
      material_id: "mat-1",
      material_title: "Calculus",
      section_id: "sec-1",
      section_title: "Integrals",
      score_trend: "new",
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: "",
      created_at: 100,
      updated_at: 100,
      question: "Which ocean?",
      options: { A: "Pacific", B: "Atlantic" },
      question_type: "single_choice",
    },
    state: {
      version: 2,
      review_count: 2,
      is_mistake: true,
      due_at: 100,
      retrievability: 0.78,
      schedule_reason: "rescue_cliff",
    },
  });
  vi.mocked(api.checkPracticeAnswer).mockResolvedValueOnce({ correct: false });
  vi.mocked(api.savePracticeReview).mockResolvedValueOnce({ ...reviewedCard,
    due_at: 100600,
    is_mistake: true,
    correct: false,
    rating: "again",
  });

  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  expect(await screen.findByTestId("practice-fsrs-pill")).toHaveTextContent("78%");

  // Enter Timed Exam Mode -> answer wrong -> persists review('again') & offers 1-click drill-misses button
  fireEvent.click(screen.getByTestId("exam-mode-toggle"));
  expect(screen.getByTestId("exam-mode-banner")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "A Pacific" }));
  fireEvent.keyDown(document.body, { key: "Enter", ctrlKey: true, isComposing: true });
  expect(api.savePracticeReview).not.toHaveBeenCalled();
  if (trigger === "button") fireEvent.click(screen.getByTestId("exam-mode-submit-btn"));
  else fireEvent.keyDown(document.body, { key: "Enter", ctrlKey: trigger === "Ctrl+Enter" });

  expect(await screen.findByTestId("exam-mode-report")).toBeInTheDocument();
  expect(api.savePracticeReview).toHaveBeenCalledWith(
    8,
    expect.objectContaining({ version: 2, rating: "again", answer: "A" }),
    undefined,
  );
  expect(screen.getByTestId("exam-mode-persisted-note")).toBeInTheDocument();

  // 1-click drill misses exits Exam Mode and reloads ONLY the missed question
  fireEvent.click(screen.getByTestId("exam-mode-drill-misses-btn"));
  expect(await screen.findByTestId("practice-fsrs-pill")).toBeInTheDocument();
  expect(screen.queryByTestId("exam-mode-report")).toBeNull();
});

it.each(["objective", "handwritten"])("keeps a failed %s exam save on the same question and retries its original grade", async (kind) => {
  const saveReview = vi.mocked(api.savePracticeReview);
  saveReview.mockRejectedValueOnce(new Error("Save interrupted"));
  if (kind === "handwritten") {
    const question = await api.getPracticeQuestion(8);
    vi.mocked(api.getPracticeQuestion).mockResolvedValueOnce({
      ...question,
      entry: { ...question.entry, question_type: "short_answer", options: {} },
    });
    vi.mocked(gradeSubjectiveSubmission).mockResolvedValueOnce({
      entry_id: 8,
      grade_token: "gt_prepared",
      passed: true,
      grading_mode: "multimodal_rubric",
      score_earned: 1,
      score_max: 1,
      score_ratio: 1,
      transcribed_steps: ["Pacific"],
      rubric_items: [],
      earliest_error_step: null,
      earliest_error_text: "",
      error_category: "complete",
      bug_tag: "",
      feedback_summary: "Correct",
    });
  }
  const { container } = render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  await screen.findByText("Which ocean?");
  fireEvent.click(screen.getByTestId("exam-mode-toggle"));
  if (kind === "handwritten") {
    const fileInput = container.querySelector('input[type="file"]')!;
    fireEvent.change(fileInput, { target: { files: [new File(["sample"], "answer.png", { type: "image/png" })] } });
    await screen.findByTestId("handwritten-preview-pill");
  } else {
    fireEvent.click(screen.getByRole("radio", { name: "B Atlantic" }));
  }

  fireEvent.click(screen.getByTestId("exam-mode-submit-btn"));
  await screen.findByText("Save interrupted");
  expect(screen.queryByTestId("exam-mode-report")).not.toBeInTheDocument();
  expect(screen.getByText("Which ocean?")).toBeInTheDocument();

  fireEvent.click(screen.getByTestId("exam-mode-submit-btn"));
  expect(await screen.findByTestId("exam-mode-report")).toBeInTheDocument();
  expect(saveReview).toHaveBeenCalledTimes(2);
  expect(saveReview.mock.calls[1]).toEqual(saveReview.mock.calls[0]);
  expect(saveReview.mock.calls[0][1].request_id).toBeTruthy();
  expect(api.checkPracticeAnswer).toHaveBeenCalledTimes(kind === "objective" ? 1 : 0);
  expect(gradeSubjectiveSubmission).toHaveBeenCalledTimes(kind === "handwritten" ? 1 : 0);
  if (kind === "handwritten") {
    expect(vi.mocked(gradeSubjectiveSubmission).mock.calls[0][1]).toMatchObject({ exam_mode: true });
    expect(saveReview.mock.calls[0][1].grade_token).toBe("gt_prepared");
  }
});

it("keeps the selected answer when Alt+1 toggles optional CBM confidence without blocking check (R72 D1)", async () => {
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  const answer = await screen.findByRole("radio", { name: "B Atlantic" });
  fireEvent.keyDown(window, { key: "2", code: "Digit2" });
  expect(answer).toBeChecked();

  fireEvent.keyDown(window, { key: "1", code: "Digit1", altKey: true });
  expect(answer).toBeChecked();

  fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
  await waitFor(() => expect(api.checkPracticeAnswer).toHaveBeenCalledWith(8, "B", undefined));
  fireEvent.click(await screen.findByRole("button", { name: "Mastered · Next question" }));
  await waitFor(() => expect(api.savePracticeReview).toHaveBeenCalledWith(
    8, expect.objectContaining({ answer: "B", confidence: "certain" }), undefined,
  ));
});

it("does not select hidden answer choices with a shortcut during recall", async () => {
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByTestId("recall-first-toggle"));
  expect(screen.getByTestId("recall-first-cloak")).toBeInTheDocument();

  fireEvent.keyDown(window, { key: "2", code: "Digit2" });
  fireEvent.click(screen.getByTestId("recall-first-reveal-choices"));
  expect(screen.getByRole("radio", { name: "B Atlantic" })).not.toBeChecked();
});

it("never blocks Check answer on missing CBM and labels pre-answer skip as familiar-not-mastery (R72 D1)", async () => {
  vi.mocked(api.savePracticeReview).mockResolvedValueOnce({ ...reviewedCard,
    due_at: 350000,
    is_mistake: false,
    correct: null,
    rating: "good",
    familiar_skip: true,
  });
  render(<PracticeSession ids={[8]} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("radio", { name: "B Atlantic" }));
  // Pre-answer familiar skip button sends self_report=true and surfaces familiar-skip pill on cross-card bar
  fireEvent.click(screen.getByTestId("practice-skip-familiar-btn"));
  expect(await screen.findByTestId("familiar-skip-saved-pill")).toBeInTheDocument();
  expect(api.savePracticeReview).toHaveBeenCalledWith(
    8,
    expect.objectContaining({ self_report: true, rating: "good" }),
    undefined,
  );
});
