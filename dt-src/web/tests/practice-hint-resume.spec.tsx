import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { HintPanel } from "@/components/learning/practice/HintPanel";
import { initI18n } from "@/i18n/init";
import * as api from "@/lib/practice-api";
vi.mock("@/lib/practice-api", async original => ({
  ...(await original<typeof api>()),
  getPracticeHintState: vi.fn(), getPracticeHint: vi.fn(), revealPracticeSolution: vi.fn(),
}));
initI18n("en");
const blank = { hint_level_used: 0, hint_used_at: null, answer_revealed: false, answer_revealed_at: null, requests: 0, hints: {} };
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getPracticeHintState).mockResolvedValue(blank);
});
it("restores the exact saved level without generating or revealing another hint", async () => {
  vi.mocked(api.getPracticeHintState).mockResolvedValue({...blank, hint_level_used: 2, hints: {1: "Find the variable", 2: "Subtract its mean"}});
  const view = render(<HintPanel questionId={7} workspaceId="course-a" />);
  await screen.findByText("Subtract its mean");
  expect(view.container.querySelector('[data-hint-level="2"]')).not.toBeNull();
  expect(api.getPracticeHintState).toHaveBeenCalledWith(7, "course-a");
  expect(api.getPracticeHint).not.toHaveBeenCalled();
  expect(api.revealPracticeSolution).not.toHaveBeenCalled();
});
it("a failed restore is retryable and cannot silently start a new hint state", async () => {
  vi.mocked(api.getPracticeHintState).mockRejectedValueOnce(new Error("offline"));
  render(<HintPanel questionId={7} />);
  await screen.findByRole("alert");
  expect(screen.queryByRole("button", {name: "Get a hint"})).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", {name: "Retry"}));
  await screen.findByRole("button", {name: "Get a hint"});
  expect(api.getPracticeHint).not.toHaveBeenCalled();
});
it("guards repeated requests synchronously and keeps full solutions behind confirmation", async () => {
  let resolve!: (value: api.PracticeHint) => void;
  vi.mocked(api.getPracticeHint).mockImplementation(() => new Promise(done => { resolve = done; }));
  render(<HintPanel questionId={7} />);
  const getHint = await screen.findByRole("button", {name: "Get a hint"});
  act(() => { fireEvent.click(getHint); fireEvent.click(getHint); });
  expect(api.getPracticeHint).toHaveBeenCalledTimes(1);
  await act(async () => resolve({level: 1, content: "Find the mean", cached: false, created_at: 1, model: "model", prompt_version: "test", hint_level_used: 1}));
  fireEvent.click(screen.getByRole("button", {name: "Show the full solution"}));
  await screen.findByRole("alertdialog");
  expect(api.revealPracticeSolution).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", {name: "Cancel"}));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
});
