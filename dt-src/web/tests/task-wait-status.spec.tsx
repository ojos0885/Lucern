import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ChatState } from "@/features/chat/ChatStateAdapter";
import { TaskWaitStatus } from "@/components/activity/TaskWaitStatus";
import { taskWaitSnapshot } from "@/lib/task-wait";
import { initI18n } from "@/i18n/init";

initI18n("en");
const state = { sessionKey: "s1", isStreaming: true, messages: [{ role: "assistant", content: "partial",
  trace: { started_at: 100 }, events: [{ type: "content", source: "chat", stage: "responding", content: "partial", timestamp: 120, metadata: {} }] }] } as ChatState;
afterEach(() => vi.useRealTimers());

it("keeps ordinary generation out of the visible layout and announces reconnection", async () => {
  vi.useFakeTimers(); vi.setSystemTime(130_000);
  const view = render(<TaskWaitStatus state={state} onCancel={vi.fn()} />);
  expect(screen.queryByText("· 30s")).toBeNull();
  expect(screen.queryByText(/Keep DeepTutor running/)).toBeNull();
  expect(screen.queryByRole("button", {name:"View task details"})).toBeNull();
  expect(view.container.querySelector('[data-task-wait]')).toBeNull();
  const live = screen.getByRole("status");
  expect(live).toHaveTextContent("Generating an answer"); expect(live).not.toHaveTextContent(/\d/);
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(screen.queryByText(/Last progress/)).toBeNull();
  expect(view.container.textContent).not.toMatch(/\d+%/);
  view.rerender(<TaskWaitStatus state={{ ...state, connectionState: "recovering" }} onCancel={vi.fn()} />);
  expect(screen.getByRole("status")).toHaveTextContent("Reconnecting to the same task");
  expect(screen.getByRole("status")).not.toHaveClass("sr-only");
});

it("keeps an accepted stop pending, exposes retry on uncertainty, and hides only after terminal state", () => {
  const retry = vi.fn();
  const view = render(<TaskWaitStatus state={{ ...state, cancellationState: "accepted" }} onCancel={retry} />);
  expect(screen.getByRole("status")).toHaveTextContent("Stop accepted; waiting for the task to finish");
  view.rerender(<TaskWaitStatus state={{ ...state, cancellationState: "unconfirmed" }} onCancel={retry} />);
  screen.getByRole("button", { name: "Retry stop" }).click(); expect(retry).toHaveBeenCalledOnce();
  view.rerender(<TaskWaitStatus state={{ ...state, isStreaming: false }} onCancel={retry} />);
  expect(screen.queryByRole("status")).toBeNull();
});

it("unknown progress never borrows a prior turn's clock or claims a percentage", () => {
  expect(taskWaitSnapshot([])).toEqual({ label: "Waiting for the server", lastProgressAt: null });
  const view = render(<TaskWaitStatus state={{ ...state, messages: [] }} onCancel={vi.fn()} />);
  expect(screen.queryByRole("button", {name:"View task details"})).toBeNull();
  expect(screen.getByRole("status")).toHaveClass("sr-only");
  expect(view.container.textContent).not.toMatch(/\d+%/);
});

it("warns only after a real progress silence, then returns to quiet feedback", async () => {
  vi.useFakeTimers(); vi.setSystemTime(130_000);
  const view = render(<TaskWaitStatus state={state} onCancel={vi.fn()} />);
  expect(screen.getByRole('status')).toHaveClass('sr-only');
  await act(() => vi.advanceTimersByTimeAsync(50_000));
  expect(screen.getByRole('status')).toHaveTextContent('Still waiting for a task update');
  expect(screen.getByRole('status')).not.toHaveClass('sr-only');
  view.rerender(<TaskWaitStatus state={{...state, messages:[{...state.messages[0],events:[{...state.messages[0].events![0],timestamp:180}]}]}} onCancel={vi.fn()} />);
  expect(screen.getByRole('status')).toHaveClass('sr-only');
  expect(screen.queryByText(/Last progress/)).toBeNull();
});
