import React from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import KbIndexingRun from "@/components/knowledge/KbIndexingRun";
import { apiFetch } from "@/shared/api/client";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/shared/api/client", () => ({ apiFetch: vi.fn() }));
const run = { task_id: "owned", state: "running", phase: "embedding", started_at: 1, last_activity_at: 2,
  last_progress_at: 2, phase_current: 1, phase_total: 1, cancel_requested: false,
  documents: { "book.pdf": { status: "unknown", parse_reused: true }, "bad.pdf": { status: "failed", reason: "invalid_output" } } };
const json = (value: unknown) => new Response(JSON.stringify(value));

function transport(get: () => Response | Promise<Response>, cancel: () => Response | Promise<Response> = () => json({ cancel_requested: true })) {
  vi.mocked(apiFetch).mockImplementation((url, init) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if ((!init?.method || init.method === "GET") && path.endsWith("/indexing-run")) return Promise.resolve(get());
    if (init?.method === "POST" && path.endsWith("/indexing-run/owned/cancel")) return Promise.resolve(cancel());
    throw new Error(`Unexpected request: ${init?.method || "GET"} ${path}`);
  });
}

beforeEach(() => vi.resetAllMocks());
afterEach(() => vi.useRealTimers());

it("reads durable outcomes on mount and opens runs that need attention", async () => {
  transport(() => json({ run }));
  render(<KbIndexingRun kbName="kb" />);
  await screen.findByText(/book.pdf/);
  expect(apiFetch).toHaveBeenCalledWith("/api/knowledge-bases/kb/indexing-run?dt_workspace=", expect.objectContaining({ cache: "no-store", skipAuthRedirect: true }));
  expect(screen.getByText(/bad.pdf/)).toHaveTextContent("invalid_output");
  expect(screen.getByText(/Phase completion does not mean/)).toBeInTheDocument();
  expect(screen.queryByText(/Verified index version/)).not.toBeInTheDocument();
});

it("requests cancellation for the displayed owner and keeps it pending until a safe boundary", async () => {
  transport(() => json({ run }));
  render(<KbIndexingRun kbName="kb" />);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel indexing" }));
  expect(await screen.findByRole("button", { name: "Cancellation pending at a safe boundary" })).toBeDisabled();
  const posts = vi.mocked(apiFetch).mock.calls.filter(([, init]) => init?.method === "POST");
  expect(posts).toHaveLength(1);
  expect(posts[0][0]).toBe("/api/knowledge-bases/kb/indexing-run/owned/cancel?dt_workspace=");
});

it("read-only libraries have no cancellation action", async () => {
  transport(() => json({ run }));
  render(<KbIndexingRun kbName="library:kb" readOnly />);
  await screen.findByText(/book.pdf/);
  expect(screen.queryByRole("button", { name: "Cancel indexing" })).not.toBeInTheDocument();
});

it("shows parser activity without inventing a percent or claiming completion", async () => {
  const parsing = { ...run, phase: "parsing", phase_current: null, phase_total: null,
    current_document: "book.pdf", activity: "Layout analysis: 12/80 pages" };
  transport(() => json({ run: parsing }));
  render(<KbIndexingRun kbName="kb" />);
  expect(await screen.findByText(/Layout analysis: 12\/80 pages/)).toBeInTheDocument();
  expect(screen.getByText(/^Document:/)).toHaveTextContent("book.pdf");
  expect(screen.getByText(/Phase progress is indeterminate/)).toBeInTheDocument();
  expect(screen.queryByText(/Verified index version/)).not.toBeInTheDocument();
});

it("a delayed cancellation cannot replace a newer indexing run", async () => {
  vi.useFakeTimers();
  let acknowledge!: (value: Response) => void;
  let latest = { ...run, activity: "Old run" };
  const pendingCancel = new Promise<Response>(resolve => { acknowledge = resolve; });
  transport(() => json({ run: latest }), () => pendingCancel);
  await act(async () => { render(<KbIndexingRun kbName="kb" />); });
  fireEvent.click(screen.getByRole("button", { name: "Cancel indexing" }));
  latest = { ...run, task_id: "new", activity: "New run" };
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(screen.getByText("Activity: New run")).toBeInTheDocument();
  await act(async () => { acknowledge(json({ cancel_requested: true })); });
  expect(screen.getByText("Activity: New run")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Cancel indexing" })).toBeEnabled();
});

it("a poll captured before cancellation cannot clear its accepted acknowledgement", async () => {
  vi.useFakeTimers();
  let deliverPoll!: (value: Response) => void;
  let holdNextPoll = false;
  const pendingPoll = new Promise<Response>(resolve => { deliverPoll = resolve; });
  transport(() => holdNextPoll ? pendingPoll : json({ run }));
  await act(async () => { render(<KbIndexingRun kbName="kb" />); });
  holdNextPoll = true;
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Cancel indexing" })); });
  expect(screen.getByRole("button", { name: "Cancellation pending at a safe boundary" })).toBeDisabled();
  await act(async () => { deliverPoll(json({ run })); });
  expect(screen.getByRole("button", { name: "Cancellation pending at a safe boundary" })).toBeDisabled();
});

it.each([401, 500])("a failed initial read (%s) stays unknown and retries only the status read", async (status) => {
  vi.useFakeTimers();
  let failed = true;
  transport(() => failed ? new Response("", { status }) : json({ run }));
  await act(async () => { render(<KbIndexingRun kbName="kb" />); });
  expect(screen.getByRole("alert")).toHaveTextContent("Could not read indexing state");
  expect(screen.queryByText("No durable indexing run recorded yet.")).not.toBeInTheDocument();
  expect(screen.queryByText("Loading...")).not.toBeInTheDocument();
  failed = false;
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(screen.getByRole("button", { name: "Cancel indexing" })).toBeEnabled();
  expect(vi.mocked(apiFetch).mock.calls.every(([, init]) => !init?.method)).toBe(true);
});

it("elapsed time advances during a failed poll and remount restores the same pending cancellation", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(10_000);
  let failed = false;
  let latest = run;
  transport(() => failed ? new Response("", { status: 500 }) : json({ run: latest }));
  let view!: ReturnType<typeof render>;
  await act(async () => { view = render(<KbIndexingRun kbName="kb" />); });
  expect(screen.getByText(/^Runtime:/)).toHaveTextContent("9s");
  failed = true;
  await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
  expect(screen.getByText(/^Runtime:/)).toHaveTextContent("13s");
  expect(screen.getByRole("alert")).toBeInTheDocument();
  failed = false;
  latest = { ...run, cancel_requested: true };
  view.unmount();
  await act(async () => { render(<KbIndexingRun kbName="kb" />); });
  expect(screen.getByRole("button", { name: "Cancellation pending at a safe boundary" })).toBeDisabled();
  expect(screen.getByText(/^Runtime:/)).toHaveTextContent("13s");
  expect(vi.mocked(apiFetch).mock.calls.every(([, init]) => !init?.method)).toBe(true);
});

it("a rejected cancellation never pretends that the job stopped or was accepted", async () => {
  transport(() => json({ run }), () => new Response("", { status: 401 }));
  render(<KbIndexingRun kbName="kb" />);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel indexing" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Cancel indexing" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Cancellation pending at a safe boundary" })).not.toBeInTheDocument();
});
