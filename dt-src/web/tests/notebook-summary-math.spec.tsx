import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import NotebookSelector from "@/components/notebook/NotebookSelector";
import NotebookRecordRow from "@/components/notebook/NotebookRecordRow";
import type { NotebookRecordItem } from "@/lib/notebook-api";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

it("renders saved summary math and preserves its exact source when only the title is edited", async () => {
  const summary = String.raw`由 \(c=\frac{21}{4}\) 与 \(x^2\le y\le1\) 确定积分范围。`;
  const record: NotebookRecordItem = { id: "r1", type: "reading", title: "Probability $p=\\frac{1}{2}$", summary, user_query: "", output: "Unchanged answer" };
  const onEdit = vi.fn().mockResolvedValue(undefined);
  const { container } = render(<NotebookRecordRow record={record} notebooks={[]} currentNotebookId="n1" expanded onToggle={vi.fn()} onEdit={onEdit} onDelete={vi.fn()} onRelocate={vi.fn()} onOpenSession={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Probability p=1\/2/ })).toHaveAttribute("aria-expanded", "true");
  expect(container.querySelector("button .katex")).not.toBeNull();
  expect(container.querySelector("button .katex-html")?.textContent).not.toContain("$");
  const rendered = container.querySelector("[data-notebook-summary]")!;
  // The real renderer is loaded in two lazy chunks. Full-suite workers may
  // compile them after the default one-second DOM polling window has elapsed.
  await waitFor(() => expect(rendered.querySelectorAll(".katex")).toHaveLength(2), { timeout: 15000 });
  expect(rendered.querySelector(".katex-error")).toBeNull();
  expect(rendered.querySelector(".katex-html")?.textContent).not.toContain("\\frac");
  expect(record.summary).toBe(summary);
  fireEvent.click(screen.getByRole("button", { name: "Edit record" }));
  expect(screen.getByLabelText("Record title")).toHaveValue(record.title);
  expect(screen.getByLabelText("Short summary")).toHaveValue(summary);
  fireEvent.change(screen.getByLabelText("Record title"), { target: { value: "Updated title" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(onEdit).toHaveBeenCalledWith("r1", { title: "Updated title" }));
  expect(record.summary).toBe(summary);
});

it("renders existing titles and summaries in the notebook picker without altering selection data", () => {
  const note = { id: "n", name: "Folder", description: "", record_count: 1, color: "" };
  const item = { id: "r", type: "chat", user_query: "", output: "", title: "Limit $x^2$", summary: "$y=2$" };
  const pick = vi.fn();
  const { container } = render(<NotebookSelector notebooks={[note]} expandedNotebooks={new Set(["n"])}
    notebookRecordsMap={new Map([["n", [item]]])} selectedRecords={new Map()} loadingNotebooks={false}
    loadingRecordsFor={new Set()} isLoading={false} onToggleExpanded={vi.fn()} onToggleRecord={pick}
    onSelectAll={vi.fn()} onDeselectAll={vi.fn()} onClearAll={vi.fn()} onCreateSession={vi.fn()} />);
  expect(container.querySelectorAll(".katex")).toHaveLength(2);
  fireEvent.click(container.querySelector(".katex-html")!);
  expect(pick).toHaveBeenCalledWith(item, "n", "Folder");
});
