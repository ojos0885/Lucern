import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import NotebookConsole from "@/components/notebook/NotebookConsole";

const api = vi.hoisted(() => ({ list: vi.fn(), detail: vi.fn() }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock("@/lib/notebook-api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/notebook-api")>(),
  listNotebooks: api.list,
  getNotebook: api.detail,
}));

it("does not claim the notebook library is empty after failure and recovers through keyboard retry", async () => {
  api.list.mockRejectedValueOnce(new Error("Request failed: 500")).mockResolvedValueOnce([]);
  render(<NotebookConsole />);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Could not load your notebooks");
  expect(screen.queryByText("No notebooks yet.")).not.toBeInTheDocument();
  const retry = within(alert).getByRole("button", { name: "Retry" });
  retry.focus();
  await userEvent.keyboard("{Enter}");
  await waitFor(() => expect(api.list).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  expect(screen.getByText("No notebooks yet.")).toBeInTheDocument();
});

it("announces a notebook detail failure instead of presenting it as an empty notebook", async () => {
  api.list.mockResolvedValueOnce([{ id: "broken", name: "Unreadable notebook" }]);
  api.detail.mockRejectedValueOnce(new Error("Request failed: 500"));
  render(<NotebookConsole initialNotebookId="broken" />);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("This notebook could not be opened");
  expect(alert).toHaveTextContent("500");
  expect(screen.queryByText("This notebook is empty")).not.toBeInTheDocument();
});
