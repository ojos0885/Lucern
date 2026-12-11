import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import NotebookConsole from "@/components/notebook/NotebookConsole";
import type { NotebookDetail } from "@/lib/notebook-api";

const api = vi.hoisted(() => ({ list: vi.fn(), detail: vi.fn(), remove: vi.fn() }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/lib/notebook-api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/notebook-api")>(),
  listNotebooks: api.list,
  getNotebook: api.detail,
  deleteNotebook: api.remove,
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

it("uses known metadata while detail is pending, hides unknown count, and disables detail actions", async () => {
  const pending = deferred<NotebookDetail>();
  api.list.mockResolvedValueOnce([{ id: "n1", name: "Probability notebook", record_count: 4 }]);
  api.detail.mockReturnValueOnce(pending.promise);
  render(<NotebookConsole initialNotebookId="n1" />);
  const heading = await screen.findByRole("heading", { name: "Probability notebook" });
  const header = heading.closest("header")!;
  expect(within(header).queryByText(/\d+ records/)).not.toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Loading...");
  expect(screen.queryByText("This notebook is empty")).not.toBeInTheDocument();
  expect(within(header).getByRole("button", { name: "Export as Markdown" })).toBeDisabled();
  const remove = within(header).getByRole("button", { name: "Delete notebook" });
  expect(remove).toBeDisabled();
  fireEvent.click(remove);
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  expect(api.remove).not.toHaveBeenCalled();
  // An actual successful empty detail is the first point at which 0 is known.
  await act(async () => pending.resolve({ id: "n1", name: "Probability notebook", records: [] }));
  await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  expect(within(header).getByText("0 records")).toBeVisible();
  expect(screen.getByText("This notebook is empty")).toBeVisible();
  expect(remove).toBeEnabled();
});

it("does not expose the previous notebook name, count, or delete target during selection changes", async () => {
  const pending = deferred<NotebookDetail>();
  api.list.mockResolvedValueOnce([
    { id: "old", name: "Previous notebook", record_count: 1 },
    { id: "new", name: "Next notebook", record_count: 2 },
  ]);
  api.detail.mockResolvedValueOnce({ id: "old", name: "Previous notebook", records: [{ id: "r1", title: "Previous record", type: "chat", output: "saved", user_query: "" }] });
  api.detail.mockReturnValueOnce(pending.promise);
  const { rerender } = render(<NotebookConsole initialNotebookId="old" />);
  await screen.findByText("1 records");
  rerender(<NotebookConsole initialNotebookId="new" />);
  const heading = await screen.findByRole("heading", { name: "Next notebook" });
  const header = heading.closest("header")!;
  expect(within(header).queryByText(/records/)).not.toBeInTheDocument();
  expect(within(header).queryByText("Previous notebook")).not.toBeInTheDocument();
  expect(within(header).getByRole("button", { name: "Delete notebook" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: /Previous record/ })).not.toBeInTheDocument();
  await act(async () => pending.resolve({ id: "new", name: "Next notebook", records: [] }));
  await waitFor(() => expect(within(header).getByText("0 records")).toBeVisible());
});
