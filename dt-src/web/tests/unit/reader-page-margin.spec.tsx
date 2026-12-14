import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MarginNotes, PageExcerpt, marginExcerpt } from "@/components/reading/workspace/ReaderMargin";
import { createBriefSession } from "@/components/reading/workspace/brief-session";

const { save, unit } = vi.hoisted(() => ({ save: vi.fn(), unit: vi.fn() }));
vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({ material: { material_id: "slides", revision: 2 }, annotations: [], saveMark: save }),
}));
vi.mock("@/lib/reading-api", () => ({ getUnitText: unit }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

describe("Reading margins", () => {
  beforeEach(() => { vi.clearAllMocks(); });
  it("extracts an intact sentence instead of joining labels or exposing a split formula", () => {
    const line = "The effect of aliasing is to wrap frequencies.";
    expect(marginExcerpt(["33", "Aliasing", "ω", "2", "Input frequency", line].join("\n")))
      .toEqual({ title: "Aliasing", passage: line });
    expect(marginExcerpt("# 第 Ⅲ 问\n一条 9 Hz 的余弦波，每秒采样 10 次。").title).toBe("第 Ⅲ 问");
    expect(marginExcerpt("$$\n\n$$\n$x = 9 Hz and more")).toEqual({ title: "", passage: "" });
  });
  it("drops an excerpt response after leaving a page", async () => {
    let finish!: (value: unknown) => void;
    unit.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    unit.mockResolvedValueOnce({ locator: 34, text: "Next slide\nCheck the new axes here." });
    const view = (page: number) => <PageExcerpt key={page} materialId="slides" page={page} isSection={false} />;
    const { rerender } = render(view(33));
    await waitFor(() => expect(unit).toHaveBeenCalledOnce());
    const request = unit.mock.calls[0][2] as AbortSignal;
    rerender(view(34));
    expect(request.aborted).toBe(true);
    await screen.findByText("Next slide");
    await act(async () => finish({ locator: 33, text: "Late from 33" }));
    expect(screen.queryByText("Late from 33")).toBeNull();
    expect(screen.getByText("Next slide")).toBeVisible();
  });
  it("keeps unsent notes with their source and retains them after a failed save", async () => {
    const session = createBriefSession();
    const view = (page: number) => <MarginNotes key={page} session={session} identity={String(page)}
      materialId="slides" page={page} isSection={false} />;
    const { rerender } = render(view(33));
    const input = () => screen.getByRole("textbox");
    fireEvent.change(input(), { target: { value: "Read the scale" } });
    rerender(view(34));
    expect(input()).toHaveValue("");
    rerender(view(33));
    expect(input()).toHaveValue("Read the scale");
    save.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    fireEvent.keyDown(input(), { key: "Enter", ctrlKey: true });
    expect((await screen.findByRole("alert")).textContent).toBe("reader.margin.failed");
    expect(input()).toHaveValue("Read the scale");
    fireEvent.click(screen.getByText("reader.margin.save"));
    await waitFor(() => expect(input()).toHaveValue(""));
    expect(save).toHaveBeenCalledTimes(2);
    expect(save.mock.calls[1][0]).toMatchObject({ locator: 33, kind: "note", note: "Read the scale" });
  });
});
