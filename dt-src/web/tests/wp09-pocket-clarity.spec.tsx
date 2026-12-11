import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PocketCaptureStudio } from "@/components/pocket/PocketCaptureStudio";
import { createPocketCapture } from "@/lib/deterministic-sync";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/lib/deterministic-sync", () => ({
  createPocketCapture: vi.fn(), uploadSyncBlob: vi.fn(),
}));
afterEach(cleanup);

it("keeps the draft and uses the same capture ID when an interrupted upload is retried", async () => {
  const send = vi.mocked(createPocketCapture);
  send.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ capture: null, applied: 1, lamport_hwm: 1 });
  render(<PocketCaptureStudio />);
  const draft = screen.getByRole("textbox", { name: "Draft" });
  fireEvent.change(draft, { target: { value: "page 12, exercise 4" } });
  fireEvent.click(screen.getByRole("button", { name: "Send to desktop" }));
  expect(await screen.findByText("offline")).toBeVisible();
  expect(draft).toHaveValue("page 12, exercise 4");
  fireEvent.click(screen.getByRole("button", { name: "Send to desktop" }));
  await waitFor(() => expect(draft).toHaveValue(""));
  expect(send.mock.calls[1][0]).toEqual(send.mock.calls[0][0]);
  expect(send.mock.calls[1][0]).toMatchObject({ kind: "quick_note", content: "page 12, exercise 4" });
});
