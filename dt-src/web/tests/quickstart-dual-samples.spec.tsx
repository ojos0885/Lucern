import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QuickstartSamplePackCard } from "@/components/learning/QuickstartSamplePackCard";
import * as exportApi from "@/lib/practice-export-api";

const mockPush = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

describe("M9-B3 QuickstartSamplePackCard 60s Dual Featured Sample Packs", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders featured kuttler textbook + dppo paper dual strip and launches in 1 click", async () => {
    vi.spyOn(exportApi, "getSamplePacksStatus").mockResolvedValue({
      packs: [
        {
          pack_id: "kuttler-linalg-ch1-3",
          domain: "textbook",
          featured: true,
          license_spdx: "CC-BY-4.0",
          title: "线性代数基础教程（第 1–3 章）",
          summary: "Open linear algebra textbook",
          page_count: 48,
          question_count: 1,
          installed: false,
        } as unknown as exportApi.SamplePackCatalogItem,
        {
          pack_id: "arxiv-ccby-dppo-2409-00588",
          domain: "paper",
          featured: true,
          license_spdx: "CC-BY-4.0",
          title: "DPPO 扩散策略优化（arXiv:2409.00588）",
          summary: "Top-venue ML paper",
          page_count: 46,
          question_count: 1,
          installed: false,
        } as unknown as exportApi.SamplePackCatalogItem,
      ],
      installed: [],
    });

    const installSpy = vi.spyOn(exportApi, "installSamplePack").mockResolvedValue({
      pack_id: "kuttler-linalg-ch1-3" as exportApi.SamplePackId,
      title: "线性代数基础教程（第 1–3 章）",
      material_id: "f2262cbd19b31e39",
      workspace_id: "rw_kuttler_1",
      question_count: 1,
      read_href: "/learning/reading/rw_kuttler_1?material=f2262cbd19b31e39&unit=1",
      practice_href: "/learning/practice?autostart=daily&limit=3",
    });

    render(<QuickstartSamplePackCard variant="cockpit" showPickerWhenEmpty />);

    expect(await screen.findByTestId("quickstart-dual-sample-strip")).toBeTruthy();
    expect(screen.getByTestId("quickstart-dual-card-kuttler-linalg-ch1-3")).toBeTruthy();
    expect(screen.getByTestId("quickstart-dual-card-arxiv-ccby-dppo-2409-00588")).toBeTruthy();

    fireEvent.click(screen.getByTestId("quickstart-dual-launch-kuttler-linalg-ch1-3"));
    await waitFor(() =>
      expect(installSpy).toHaveBeenCalledWith("kuttler-linalg-ch1-3", "zh", expect.any(String)),
    );
    await waitFor(() =>
      expect(mockPush).toHaveBeenCalledWith(
        expect.stringContaining("/learning/reading/rw_kuttler_1?material=f2262cbd19b31e39&unit=1"),
      ),
    );
  });

  it("hides dual strip gracefully when status.packs is empty", async () => {
    vi.spyOn(exportApi, "getSamplePacksStatus").mockResolvedValue({
      packs: [],
      installed: [],
    });

    render(<QuickstartSamplePackCard variant="cockpit" showPickerWhenEmpty />);

    expect(await screen.findByTestId("quickstart-sample-pack-card")).toBeTruthy();
    expect(screen.queryByTestId("quickstart-dual-sample-strip")).toBeNull();
  });
});
