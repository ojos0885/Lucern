import test from "node:test";
import assert from "node:assert/strict";

import { extractQuizQuestionsForMessage, extractQuizTurnId } from "../lib/quiz-types";
import { terminalTurnOutcome } from "../lib/turn-outcome";

const partialCards = [1, 2].map(index => ({ type: "content", metadata: {
  call_kind: "quiz_question_emitted", question_index: index,
  qa_pair: { question_id: `q_${index}`, question: `Accepted ${index}`, correct_answer: "A" },
} }));

test("failed and cancelled final results retain earlier cards without duplicates", () => {
  for (const status of ["failed", "cancelled"]) {
    const events = [...partialCards, { type: "done", metadata: { status } }];
    assert.equal(terminalTurnOutcome(events), status);
    assert.deepEqual(extractQuizQuestionsForMessage(events, { summary: { success: false, results: [] } })?.map(q => q.question_id), ["q_1", "q_2"]);
    const merged = extractQuizQuestionsForMessage(events, { summary: { success: false, results: [{ qa_pair: { question_id: "q_1", question: "Updated accepted 1" } }] } });
    assert.equal(merged?.length, 2);
    assert.equal(merged?.[0].question, "Updated accepted 1");
    assert.equal(merged?.[1].question_id, "q_2");
  }
});

test("a complete successful quiz result is authoritative and never duplicated with streamed cards", () => {
  const events = [...partialCards, { type: "done", metadata: { status: "completed" } }];
  const result = { summary: { success: true, results: [1, 2, 3].map(index => ({ qa_pair: { question_id: `q_${index}`, question: `Final ${index}` } })) } };
  assert.deepEqual(extractQuizQuestionsForMessage(events, result)?.map(q => q.question), ["Final 1", "Final 2", "Final 3"]);
  assert.equal(extractQuizQuestionsForMessage(events, { summary: { success: true, results: [] } }), null);
});

test("a failed attempt followed by completed DONE is not a failed turn", () => {
  assert.equal(terminalTurnOutcome([{ type: "error", metadata: { call_id: "attempt-1" } }, { type: "done", metadata: { status: "completed" } }]), "completed");
  assert.equal(terminalTurnOutcome([{ type: "error", metadata: { turn_terminal: true, status: "failed" } }]), "failed");
});

test("a failed capability result is not relabelled successful by transport completion", () => {
  assert.equal(terminalTurnOutcome([{ type: "result", metadata: { summary: { success: false } } }, { type: "done", metadata: { status: "completed" } }]), "failed");
  assert.equal(terminalTurnOutcome([{ type: "result", metadata: { summary: { success: false } } }, { type: "result", metadata: { summary: { success: true } } }, { type: "done", metadata: { status: "completed" } }]), "completed");
});

// Regression tests for issue #677: during streaming generation the final
// ``result`` event hasn't landed yet, but the quiz card still needs its turn
// identity so notebook lookups/writes stay scoped to this quiz instead of
// falling back to the previous quiz's session-wide state.

test("extractQuizTurnId reads the turn id from streamed events before result", () => {
  const events = [
    { type: "stage_start", turn_id: "turn_B" },
    {
      type: "content",
      turn_id: "turn_B",
      metadata: { call_kind: "quiz_question_emitted" },
    },
  ];
  assert.equal(extractQuizTurnId(events), "turn_B");
});

test("extractQuizTurnId prefers the result event's turn id", () => {
  const events = [
    { type: "content", turn_id: "turn_stream" },
    { type: "result", turn_id: "turn_result" },
  ];
  assert.equal(extractQuizTurnId(events), "turn_result");
});

test("extractQuizTurnId skips events without a turn id", () => {
  const events = [
    { type: "session" },
    { type: "content", turn_id: "" },
    { type: "content", turn_id: "turn_C" },
  ];
  assert.equal(extractQuizTurnId(events), "turn_C");
});

test("extractQuizTurnId returns null for legacy turn-less events", () => {
  assert.equal(extractQuizTurnId(undefined), null);
  assert.equal(extractQuizTurnId([]), null);
  assert.equal(extractQuizTurnId([{ type: "content" }]), null);
});
