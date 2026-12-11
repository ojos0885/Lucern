import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import KbTaskLogs from "@/components/knowledge/KbTaskLogs";
import type { KnowledgeBase } from "@/lib/knowledge-helpers";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string, values: Record<string, unknown> = {}) =>
    key.replace(/\{\{(\w+)\}\}/g, (_, name) => String(values[name] ?? "")) }),
}));
vi.mock("@/components/common/ProcessLogs", () => ({ default: () => <div>Logs</div> }));
afterEach(cleanup);

const kb = {
  name: "Probability", status: "processing", statistics: { raw_documents: 1 },
  progress: { task_id: "new", stage: "processing_documents", phase: "parsing", progress_known: false, progress_percent: 0 },
} as KnowledgeBase;

it("unknown progress has no numeric accessibility value or artificial fill", () => {
  render(<KbTaskLogs kb={kb} />);
  const bar = screen.getByRole("progressbar");
  expect(bar).not.toHaveAttribute("aria-valuenow");
  expect(bar).toHaveAttribute("aria-valuetext", "Phase progress is indeterminate.");
  expect(bar.childElementCount).toBe(0);
  expect(screen.queryByText(/0%/)).toBeNull();
});

it("parser step completion stays processing and becomes unknown during asset preparation", () => {
  const parsed: KnowledgeBase = { ...kb, progress: {
    ...kb.progress, progress_known: true, progress_percent: 100, current: 424, total: 424,
    progress_scope: "parser_step", phase_elapsed_seconds: 18.2,
    message_key: "Pages processed in {{file}}: {{current}}/{{total}}",
    message_params: { file: "book.pdf", current: 424, total: 424 },
    parser_activity: { file_name: "book.pdf", step: "parser", unit: "pages", current: 424, total: 424, step_started_at: 1, step_seconds: {} },
  } };
  const view = render(<KbTaskLogs kb={parsed} />);
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
  expect(screen.getByText("Pages processed in book.pdf: 424/424")).toBeVisible();
  expect(screen.getByText(/Phase completion does not mean the whole index is ready/)).toBeVisible();
  expect(screen.getByText(/Observed phase time: 18 s/)).toBeVisible();
  view.rerender(<KbTaskLogs kb={{ ...kb, progress: {
    ...kb.progress, message_key: "Preparing document images: {{file}}", message_params: { file: "book.pdf" },
    parser_activity: { file_name: "book.pdf", step: "visual_assets", unit: null, current: null, total: null, step_started_at: 2, step_seconds: { parser: 18.2 } },
  } }} />);
  expect(screen.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow");
  expect(screen.getByText("Preparing document images: book.pdf")).toBeVisible();
  expect(screen.queryByText(/100%/)).toBeNull();
});

it("a measured zero remains a real zero without a four-percent decoration", () => {
  render(<KbTaskLogs kb={{ ...kb, progress: { ...kb.progress, phase: "embedding", progress_known: true, current: 0, total: 203 } }} />);
  const bar = screen.getByRole("progressbar");
  expect(bar).toHaveAttribute("aria-valuenow", "0");
  expect(bar.firstElementChild).toHaveStyle({ width: "0%" });
});
