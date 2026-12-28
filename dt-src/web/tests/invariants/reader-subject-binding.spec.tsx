import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TextbookKcBridgeChip } from "@/components/reading/TextbookKcBridgeChip";
import { textbookSubject } from "@/components/reading/textbook-subject";
import { STEM_ATLAS_SUBJECTS } from "@/features/pedagogy/data/stem-atlas-catalog";

const api = vi.hoisted(() => ({
  links: vi.fn(), save: vi.fn(), catalog: vi.fn(), start: vi.fn(), outline: vi.fn(),
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "zh" } }),
}));
vi.mock("@/shared/ui/Dialog", () => ({ Dialog: ({ children }: React.PropsWithChildren) => <div>{children}</div> }));
vi.mock("@/lib/learning-api", () => ({ listTextbookKcLinks: api.links, createTextbookKcLink: api.save }));
vi.mock("@/features/pedagogy/transport/stem-atlas-api", () => ({ fetchStemSubjectOutline: api.outline }));
vi.mock("@/features/pedagogy/transport/atlas-packs-api", () => ({
  fetchAtlasPackCatalog: api.catalog,
  installAtlasPack: api.start,
  isAtlasPackTaskTerminal: (status: string) => ["completed", "failed", "cancelled"].includes(status),
  formatPackSizeMb: () => "3 MB",
}));

const outline = (id: string) => ({
  subject_id: id, units: [{ unit_id: "u1", name_zh: "极限", topics: [
    { sub_kcs: [{ sub_kc_id: id + ".u1.t1.s1", name_zh: "数列极限" }] },
  ] }],
});
const show = async (title: string) => {
  render(<TextbookKcBridgeChip workspaceId="math" materialId="calculus" materialTitle={title} currentLocator={5} />);
  fireEvent.click(screen.getByTestId("textbook-kc-bridge-trigger"));
  const subject = await screen.findByTestId("bridge-subject-select");
  await waitFor(() => expect(subject).toBeEnabled());
  return subject;
};
beforeEach(() => {
  api.links.mockResolvedValue([]);
  api.catalog.mockResolvedValue({ packs: [] });
  api.start.mockResolvedValue({ status: "completed", subject_id: "u_calc", task_id: "install-1" });
  api.outline.mockImplementation((id: string) => Promise.resolve(outline(id)));
  api.save.mockImplementation((_id, link) => Promise.resolve({ ...link, link_id: "link" }));
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.sessionStorage.clear();
});

describe("reader course-pack bridge", () => {
  it("resolves exact page, title and scoped subject without guessing a grade", () => {
    const choose = (name: string, focus = "all") => textbookSubject(STEM_ATLAS_SUBJECTS, [], 4, name, focus);
    expect(choose("大学线性代数.pdf")).toBe("u_linalg");
    expect(choose("高数（上）")).toBe("u_calc");
    expect(choose("高等数学", "j_chem")).toBe("u_calc");
    expect(choose("Calculus_notes")).toBe("u_calc");
    expect(choose("physics")).toBe("");
    expect(choose("笔记1", "h_phys")).toBe("h_phys");
    expect(choose("笔记1", "retired")).toBe("");
    expect(textbookSubject(STEM_ATLAS_SUBJECTS, [
      { subject_id: "h_phys", locator_from: 1, locator_to: 3 },
      { subject_id: "u_prob", locator_from: 4, locator_to: 7 },
    ], 5, "高等数学", "j_chem")).toBe("u_prob");
  });

  it("keeps an unknown subject unset without requesting an outline", async () => {
    expect(await show("练习册")).toHaveValue("");
    expect(api.outline).not.toHaveBeenCalled();
    expect(screen.getByTestId("bridge-save-btn")).toBeDisabled();
  });

  it("requires a user click before a download, then binds to the installed subject on page 5", async () => {
    api.catalog.mockResolvedValue({ packs: [{ subject_id: "u_calc", installed: false, size_bytes: 3000000 }] });
    expect(await show("高等数学")).toHaveValue("u_calc");
    const download = await screen.findByTestId("bridge-pack-action");
    expect(api.start).not.toHaveBeenCalled();
    expect(api.outline).not.toHaveBeenCalled();
    expect(screen.getByTestId("bridge-save-btn")).toBeDisabled();
    fireEvent.click(download);
    await waitFor(() => expect(screen.getByTestId("bridge-save-btn")).toBeEnabled());
    expect(api.start).toHaveBeenCalledTimes(1);
    expect(api.outline).toHaveBeenCalledWith("u_calc", { workspaceId: "math" });
    fireEvent.click(screen.getByTestId("bridge-save-btn"));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("calculus", expect.objectContaining({
      subject_id: "u_calc", atlas_kc_id: "u_calc.u1.t1.s1", locator_from: 5, locator_to: 5,
    }), "math"));
  });

  it("ignores a late outline from an earlier subject and never binds a stale point", async () => {
    let publish!: (value: unknown) => void;
    api.outline.mockImplementationOnce(() => new Promise((resolve) => { publish = resolve; }));
    const selector = await show("微积分");
    await waitFor(() => expect(api.outline).toHaveBeenCalledTimes(1));
    fireEvent.change(selector, { target: { value: "h_phys" } });
    await waitFor(() => expect(screen.getByTestId("bridge-kc-select")).toHaveValue("h_phys.u1.t1.s1"));
    await act(async () => { publish(outline("u_calc")); });
    expect(screen.getByTestId("bridge-kc-select")).toHaveValue("h_phys.u1.t1.s1");
    api.outline.mockRejectedValueOnce(new Error("offline"));
    fireEvent.change(selector, { target: { value: "u_prob" } });
    await screen.findByText("phase1_ui.textbookBridge.retryOutline");
    expect(screen.getByTestId("bridge-save-btn")).toBeDisabled();
  });
});
