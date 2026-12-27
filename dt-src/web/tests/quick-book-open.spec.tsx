import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QuickPdfDropEntry } from "@/components/chat/home/onboarding/QuickPdfDropEntry";

const mocks = vi.hoisted(() => ({ push: vi.fn(), ingest: vi.fn(), open: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: mocks.push }) }));
vi.mock("@/lib/beta-telemetry", () => ({ recordBetaEvent: vi.fn() }));
vi.mock("@/features/knowledge/api/catalog", () => ({ ingestUnifiedBook: mocks.ingest }));
vi.mock("@/lib/reading-workspace-reuse", () => ({ openOrReuseReadingWorkspace: mocks.open }));

it("P1-03 imports a book with its chosen subject and retries opening without reuploading", async () => {
  const file = new File(["%PDF"], "Limits.pdf", { type: "application/pdf" });
  const onBusy = vi.fn();
  mocks.ingest.mockResolvedValue({ material_id: "book1" });
  mocks.open.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ workspace_id: "shelf" });
  render(<QuickPdfDropEntry selectedBook={{ file, title: "Limits", subject: "u_calc", disabled: false, onBusy }} />);
  fireEvent.click(screen.getByRole("button", { name: "Import and read" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("offline");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(mocks.push).toHaveBeenCalledTimes(1));
  expect(mocks.ingest).toHaveBeenCalledTimes(1);
  expect(mocks.ingest).toHaveBeenCalledWith(file, expect.objectContaining({
    kbName: "Limits", subjectId: "u_calc", reuse: true,
  }));
  expect(mocks.open.mock.calls[1][0]).toEqual(mocks.open.mock.calls[0][0]);
  const dest = new URL(mocks.push.mock.calls[0][0], "http://localhost");
  expect(dest.pathname).toBe("/learning/reading/shelf");
  expect(dest.searchParams.get("material")).toBe("book1");
  expect(dest.searchParams.get("breakdown")).toBe("1");
  // A routine open must not replay a page-one citation on every refresh.
  expect(dest.searchParams.has("unit")).toBe(false);
  expect(dest.searchParams.has("page")).toBe(false);
  expect(onBusy).toHaveBeenLastCalledWith(false);
});

it("opens the breakdown controls on the very first PDF from the welcome desk", async () => {
  mocks.push.mockClear();
  mocks.ingest.mockResolvedValueOnce({ material_id: "calculus-notes" });
  mocks.open.mockResolvedValueOnce({ workspace_id: "desk" });
  const { container } = render(<QuickPdfDropEntry surface="chat" variant="desk" />);
  const pdf = new File(["%PDF"], "Practice.pdf", { type: "application/pdf" });
  const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
  fireEvent.change(input, { target: { files: [pdf] } });
  await waitFor(() => expect(mocks.push).toHaveBeenCalledOnce());
  const dest = new URL(mocks.push.mock.calls[0][0], "http://localhost");
  expect(dest.pathname).toBe("/learning/reading/desk");
  expect(dest.searchParams.get("material")).toBe("calculus-notes");
  expect(dest.searchParams.get("breakdown")).toBe("1");
  expect(dest.searchParams.has("page")).toBe(false);
});
