import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useRef } from "react";
import { QuickstartSamplePackCard } from "@/components/learning/QuickstartSamplePackCard";
import { FeatureSpotlight } from "@/components/help/FeatureSpotlight";
import { resetAllFeatureSpotlights } from "@/lib/feature-spotlights";
import DocumentParsingSettingsPage from "@/features/settings/sections/DocumentParsingSettingsSection";
import * as exportApi from "@/lib/practice-export-api";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/learning/reading/materials",
  useSearchParams: () => new URLSearchParams(),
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

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ applying: false, draftRevision: 0 }),
}));

vi.mock("@/features/settings/store/useStagedSettings", () => ({
  useStagedSettings: <T,>(
    _key: string,
    live: T,
    setLive: React.Dispatch<React.SetStateAction<T>>,
  ) => [live, setLive] as const,
}));

vi.mock("@/features/settings/sections/ImageDescriptionModelSetting", () => ({
  ImageDescriptionModelSetting: () => <div data-testid="mock-img-desc" />,
}));

vi.mock("@/components/settings/MinerUEngineSettings", () => ({
  MinerUEngineSettings: () => <div data-testid="mock-mineru" />,
}));

function SpotlightHarness() {
  const ref = useRef<HTMLButtonElement | null>(null);
  return (
    <div>
      <button ref={ref} type="button" data-testid="anchor-btn">
        Snip
      </button>
      <FeatureSpotlight
        id="test_snip_tip"
        anchorRef={ref}
        title="框选识题"
        description="按住 Alt + 拖拽框选公式"
      />
    </div>
  );
}

describe("R71 Batch B · Day-1 Sample Packs, Spotlights & Parsing Scenarios", () => {
  beforeEach(() => {
    window.localStorage.clear();
    resetAllFeatureSpotlights();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders dual Day-1 sample packs, installs STEM pack, and cleans up trace-free", async () => {
    const getStatusSpy = vi
      .spyOn(exportApi, "getSamplePacksStatus")
      .mockResolvedValueOnce({ packs: [], installed: [] })
      .mockResolvedValueOnce({
        packs: [],
        installed: [
          {
            pack_id: "stem_math",
            title: "【体验包】概率与微积分直觉速览",
            material_id: "mat_sample_1",
            workspace_id: "ws_sample_1",
            question_count: 3,
            read_href: "/learning/reading/ws_sample_1?material=mat_sample_1&unit=1",
            practice_href: "/learning/practice",
            installed_at: 1700000000,
          },
        ],
      })
      .mockResolvedValueOnce({ packs: [], installed: [] });

    const installSpy = vi.spyOn(exportApi, "installSamplePack").mockResolvedValue({
      pack_id: "stem_math",
      title: "【体验包】概率与微积分直觉速览",
      material_id: "mat_sample_1",
      workspace_id: "ws_sample_1",
      question_count: 3,
      read_href: "/learning/reading/ws_sample_1?material=mat_sample_1&unit=1",
      practice_href: "/learning/practice",
      installed_at: 1700000000,
    });
    const removeSpy = vi.spyOn(exportApi, "removeSamplePacks").mockResolvedValue({
      removed_packs: ["stem_math"],
      removed_questions: 3,
      removed_materials: 1,
    });

    render(<QuickstartSamplePackCard variant="cockpit" showPickerWhenEmpty />);

    expect(await screen.findByTestId("quickstart-sample-pack-card")).toBeTruthy();
    expect(screen.getByTestId("sample-pack-install-stem")).toBeTruthy();
    expect(screen.getByTestId("sample-pack-install-humanities")).toBeTruthy();
    expect(screen.getByTestId("sample-pack-install-exam-cert")).toBeTruthy();

    fireEvent.click(screen.getByTestId("sample-pack-install-stem"));
    await waitFor(() => expect(installSpy).toHaveBeenCalledWith("stem_math", "zh", expect.any(String)));
    await waitFor(() =>
      expect(pushMock).toHaveBeenCalledWith(
        expect.stringContaining("/learning/reading/ws_sample_1?material=mat_sample_1&unit=1"),
      ),
    );

    expect(await screen.findByTestId("sample-pack-active-strip")).toBeTruthy();
    expect(screen.getByTestId("sample-pack-open-reader")).toBeTruthy();

    fireEvent.click(screen.getByTestId("sample-pack-cleanup-btn"));
    await waitFor(() => expect(removeSpy).toHaveBeenCalledTimes(1));
    expect(await screen.findByTestId("quickstart-sample-pack-card")).toBeTruthy();
    expect(getStatusSpy).toHaveBeenCalledTimes(3);
  });

  it("shows non-blocking FeatureSpotlight, dismisses permanently, and replays on reset", async () => {
    const { unmount } = render(<SpotlightHarness />);
    expect(await screen.findByTestId("feature-spotlight-test_snip_tip")).toBeTruthy();

    fireEvent.click(screen.getByTestId("spotlight-dismiss-test_snip_tip"));
    await waitFor(() =>
      expect(screen.queryByTestId("feature-spotlight-test_snip_tip")).toBeNull(),
    );

    unmount();
    render(<SpotlightHarness />);
    expect(screen.queryByTestId("feature-spotlight-test_snip_tip")).toBeNull();

    act(() => {
      resetAllFeatureSpotlights();
    });
    expect(await screen.findByTestId("feature-spotlight-test_snip_tip")).toBeTruthy();
  });

  it("switches only to installed parser on scenario quick-pick and warns when uninstalled", async () => {
    const mockPayload = {
      engine: "text_only",
      engines: {},
      available_engines: [
        { id: "text_only", name: "Text-only", description: "", needs_local_models: false, available: true },
        { id: "mineru", name: "MinerU", description: "", needs_local_models: true, available: false },
        { id: "docling", name: "Docling", description: "", needs_local_models: true, available: false },
        { id: "liteparse", name: "LiteParse", description: "", needs_local_models: false, available: true },
        { id: "markitdown", name: "MarkItDown", description: "", needs_local_models: false, available: false },
      ],
      readiness: {},
      installable: ["mineru", "docling", "markitdown"],
      mineru: { api_token_set: false },
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => mockPayload,
    } as Response);

    render(<DocumentParsingSettingsPage />);
    expect(await screen.findByTestId("parsing-scenario-cards")).toBeTruthy();

    // Uninstalled STEM scenario must NOT switch blindly — shows clear install guide
    fireEvent.click(screen.getByTestId("parsing-scenario-stem_scan"));
    expect(await screen.findByTestId("parsing-scenario-install-guide")).toBeTruthy();

    // Installed fast_pdf scenario switches cleanly to LiteParse
    fireEvent.click(screen.getByTestId("parsing-scenario-fast_pdf"));
    expect(await screen.findByTestId("parsing-scenario-switched-banner")).toBeTruthy();
    expect(screen.getByTestId("parsing-scenario-switched-banner").textContent).toContain("LiteParse");
  });
});
