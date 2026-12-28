import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BareDropActionChips } from "@/components/chat/home/BareDropActionChips";
import { readingMaterialRoute } from "@/lib/learning-routes";

const m = vi.hoisted(() => ({
  push: vi.fn(), upload: vi.fn(), open: vi.fn(), notice: vi.fn(), text: vi.fn(), scope: "student",
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "zh" } }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: m.push }) }));
vi.mock("@/lib/reading-api", () => ({ uploadMaterial: m.upload, getUnitText: m.text }));
vi.mock("@/lib/reading-workspace-reuse", () => ({ openOrReuseReadingWorkspace: m.open }));
vi.mock("@/lib/notifications", () => ({ notify: m.notice }));
vi.mock("@/lib/workspace-scope", async (actual) => ({
  ...(await actual<typeof import("@/lib/workspace-scope")>()),
  activeWorkspaceId: () => m.scope,
}));

beforeEach(() => {
  vi.resetAllMocks();
  m.scope = "student";
  m.upload.mockResolvedValue({ material_id: "sheet A", title: "Questions" });
  m.open.mockResolvedValue({ workspace_id: "study" });
});
afterEach(cleanup);

const pdf = { type: "file", filename: "sheet.pdf", rawFile: new File(["%PDF-"], "sheet.pdf") };

describe("uploaded question access", () => {
  it("keeps normal reader links intact and scopes the breakdown to the uploaded material", async () => {
    const normal = readingMaterialRoute("study", "sheet A", "student");
    expect(normal).not.toMatch(/breakdown/);
    const send = vi.fn();
    render(<BareDropActionChips attachments={[pdf]} onTriggerPrompt={send} />);
    const action = screen.getByTestId("attachment-breakdown");
    expect(m.upload).not.toHaveBeenCalled();
    fireEvent.click(action);
    await waitFor(() => expect(m.push).toHaveBeenCalledOnce());
    const url = new URL(m.push.mock.calls[0][0], "https://localhost");
    expect(url.pathname).toBe("/learning/reading/study");
    expect(url.searchParams.get("material")).toBe("sheet A");
    expect(url.searchParams.get("breakdown")).toBe("1");
    url.searchParams.delete("breakdown");
    expect(url.href).toBe(new URL(normal, "https://localhost").href.replace("%20", "+"));
    expect(m.upload).toHaveBeenCalledOnce();
    expect(m.open).toHaveBeenCalledWith(expect.objectContaining({ material_ids: ["sheet A"] }), "student");
    expect(send).not.toHaveBeenCalled();
  });

  it("offers a direct image question without opening a book or sending until clicked", () => {
    const send = vi.fn();
    render(<BareDropActionChips attachments={[{ type: "image", filename: "exam.png", base64: "AA==" }]}
      onTriggerPrompt={send} />);
    expect(send).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("attachment-breakdown"));
    expect(send).toHaveBeenCalledExactlyOnceWith("problemBreakdown.attachmentPrompt");
    expect(m.upload).not.toHaveBeenCalled();
  });

  it.each(["breakdown", "read"])("keeps progress on the selected %s action until the reader opens", async (choice) => {
    let finish!: (value: unknown) => void;
    m.open.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const send = vi.fn();
    render(<BareDropActionChips attachments={[pdf]} onTriggerPrompt={send} />);
    const breakdown = screen.getByTestId("attachment-breakdown");
    const read = screen.getByRole("button", { name: "Read & summarize key points" });
    const [selected, other] = choice === "breakdown" ? [breakdown, read] : [read, breakdown];

    fireEvent.click(selected);
    await waitFor(() => expect(m.open).toHaveBeenCalledOnce());
    expect(selected).toBeDisabled();
    expect(other).toBeDisabled();
    expect(other.querySelector(".animate-spin")).toBeNull();
    expect(selected.querySelector(".animate-spin")).not.toBeNull();
    expect(selected).toHaveAttribute("aria-busy", "true");
    expect(other).not.toHaveAttribute("aria-busy", "true");

    await act(async () => finish({ workspace_id: "study" }));
    expect(m.push).toHaveBeenCalledOnce();
    expect(selected).toBeEnabled();
    expect(selected).not.toHaveAttribute("aria-busy", "true");
    expect(selected.querySelector(".animate-spin")).toBeNull();
    expect(send).not.toHaveBeenCalled();
  });

  it("does not silently send the whole PDF if importing a document fails", async () => {
    m.upload.mockRejectedValueOnce(new Error("Unavailable"));
    const send = vi.fn();
    render(<BareDropActionChips attachments={[pdf]} onTriggerPrompt={send} />);
    fireEvent.click(screen.getByTestId("attachment-breakdown"));
    await waitFor(() => expect(m.notice).toHaveBeenCalledOnce());
    expect(send).not.toHaveBeenCalled();
    expect(m.push).not.toHaveBeenCalled();
    expect(screen.getByTestId("attachment-breakdown")).toBeEnabled();
  });

  it("does not open an imported sheet after switching workspaces", async () => {
    let resolve!: (value: unknown) => void;
    m.upload.mockReturnValue(new Promise((done) => { resolve = done; }));
    render(<BareDropActionChips attachments={[pdf]} onTriggerPrompt={vi.fn()} />);
    fireEvent.click(screen.getByTestId("attachment-breakdown"));
    m.scope = "someone-else";
    await act(async () => resolve({ material_id: "sheet A" }));
    expect(m.push).not.toHaveBeenCalled();
    expect(m.open).not.toHaveBeenCalled();
  });
});
