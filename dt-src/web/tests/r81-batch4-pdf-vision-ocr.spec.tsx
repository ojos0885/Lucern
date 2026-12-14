import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const visionOcrMocks = vi.hoisted(() => ({
  getLocalOcrJob: vi.fn(),
  runPageFormulaHeal: vi.fn(),
  runPageVisionOcr: vi.fn(),
  runBatchVisionOcr: vi.fn(),
  startLocalOcrJob: vi.fn(),
}));

const apiMocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const template = typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
      return template.replace(/\{\{(\w+)\}\}/g, (_, k) => String(opts?.[k] ?? k));
    },
    i18n: { language: "en" },
  }),
}));

vi.mock("@/lib/reading-vision-ocr-api", async () => ({
  ...(await vi.importActual("@/lib/reading-vision-ocr-api")),
  getLocalOcrJob: visionOcrMocks.getLocalOcrJob,
  runPageFormulaHeal: visionOcrMocks.runPageFormulaHeal,
  runPageVisionOcr: visionOcrMocks.runPageVisionOcr,
  runBatchVisionOcr: visionOcrMocks.runBatchVisionOcr,
  startLocalOcrJob: visionOcrMocks.startLocalOcrJob,
}));

vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => "ws-r81-b4",
  scopedUrl: (url: string) => url,
}));

vi.mock("@/lib/api", () => ({
  apiUrl: (p: string) => p,
  apiFetch: (...args: unknown[]) => apiMocks.apiFetch(...args),
}));

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ applying: false, draftRevision: 0 }),
}));

vi.mock("@/features/settings/store/useStagedSettings", async () => {
  const React = await import("react");
  return {
    useStagedSettings: (_key: string, live: unknown, setLive: (v: unknown) => void) => {
      const [local, setLocal] = React.useState(live);
      React.useEffect(() => {
        setLocal(live);
      }, [live]);
      return [
        local,
        (updater: unknown) => {
          const next = typeof updater === "function" ? (updater as (v: unknown) => unknown)(local) : updater;
          setLocal(next);
          setLive(next);
        },
      ];
    },
  };
});

vi.mock("@/features/settings/sections/ImageDescriptionModelSetting", () => ({
  ImageDescriptionModelSetting: () => <div data-testid="mock-image-desc-setting" />,
}));

vi.mock("@/components/settings/MinerUEngineSettings", () => ({
  MinerUEngineSettings: () => <div data-testid="mock-mineru-settings" />,
}));

import { PdfVisionOcrBanner } from "@/components/reading/PdfVisionOcrBanner";
import DocumentParsingSettingsPage from "@/features/settings/sections/DocumentParsingSettingsSection";

describe("R81 Batch 4 — Lazy PDF Vision OCR Banner & Simplified Parsing Settings", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    visionOcrMocks.getLocalOcrJob.mockResolvedValue({
      material_id: "mat_default",
      status: "idle",
      local_ocr_available: true,
      vision_model_available: false,
      vision_model_source: "none",
      vision_model_name: "",
      total: 0,
      processed: 0,
      succeeded: 0,
    });
    visionOcrMocks.runPageFormulaHeal.mockResolvedValue({
      ok: true,
      healed: false,
      skipped: true,
      reason: "page_clean",
      locator: 2,
      revision: 1,
      markdown: "",
    });
  });

  it("hides banner on unflagged pages and runs 1-click page OCR with cached $0 badge", async () => {
    const onApplied = vi.fn();
    const { rerender } = render(
      <PdfVisionOcrBanner
        materialId="mat_b4_1"
        locator={1}
        unitCount={10}
        flaggedPages={[2, 5]}
        onApplied={onApplied}
      />,
    );
    expect(screen.queryByTestId("pdf-vision-ocr-banner")).toBeNull();

    rerender(
      <PdfVisionOcrBanner
        materialId="mat_b4_1"
        locator={2}
        unitCount={10}
        flaggedPages={[2, 5]}
        onApplied={onApplied}
      />,
    );
    expect(screen.getByTestId("pdf-vision-ocr-banner")).toBeTruthy();

    visionOcrMocks.runPageVisionOcr.mockResolvedValueOnce({
      ok: true,
      cached: true,
      vision_required: false,
      locator: 2,
      bbox_key: "full",
      markdown: "$$E = mc^2$$",
      model_used: "vlm-test",
      page_hash: "abc",
      applied: true,
      revision: 3,
    });

    fireEvent.click(screen.getByTestId("pdf-vision-ocr-page-btn"));

    await waitFor(() => {
      expect(visionOcrMocks.runPageVisionOcr).toHaveBeenCalledWith(
        "mat_b4_1",
        2,
        expect.objectContaining({ apply_to_store: true }),
        "ws-r81-b4",
      );
    });
    expect(await screen.findByTestId("pdf-vision-ocr-cached-badge")).toBeTruthy();
    expect(onApplied).toHaveBeenCalledWith(3);
  });

  it.each(["repair", "vision"])("ignores delayed %s after navigating 33 → 34 → 33", async (stage) => {
    let finish!: (result: unknown) => void;
    const delay = new Promise(resolve => { finish = resolve; });
    const request = stage === "repair" ? visionOcrMocks.runPageFormulaHeal : visionOcrMocks.runPageVisionOcr;
    request.mockReturnValueOnce(delay);
    const onApplied = vi.fn();
    const view = (locator: number) => (
      <PdfVisionOcrBanner materialId="slides" locator={locator} unitCount={61}
        flaggedPages={[33, 34]} onApplied={onApplied} />
    );
    const { rerender } = render(view(33));
    fireEvent.click(screen.getByTestId("pdf-vision-ocr-page-btn"));
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    rerender(view(34));
    rerender(view(33));
    await act(async () => {
      finish({ locator: 33, ok: true, healed: false, applied: true, revision: 11, markdown: "late result" });
      await delay;
    });
    expect(onApplied).not.toHaveBeenCalled();
    if (stage === "repair") expect(visionOcrMocks.runPageVisionOcr).not.toHaveBeenCalled();
    expect(screen.queryByText("late result")).toBeNull();
    expect(screen.getByTestId("pdf-vision-ocr-page-btn")).not.toHaveProperty("disabled", true);
  });

  it("refuses to preview a successful repair for a different page", async () => {
    const onApplied = vi.fn();
    visionOcrMocks.runPageFormulaHeal.mockResolvedValueOnce({
      ok: true, healed: true, applied: true, locator: 34, revision: 9, markdown: "page 34",
    });
    render(<PdfVisionOcrBanner materialId="slides" locator={33} unitCount={61}
      flaggedPages={[33]} onApplied={onApplied} />);
    fireEvent.click(screen.getByTestId("pdf-vision-ocr-page-btn"));
    expect(await screen.findByText(/reader\.tools\.scanMismatch/)).toBeTruthy();
    expect(onApplied).not.toHaveBeenCalled();
    expect(visionOcrMocks.runPageVisionOcr).not.toHaveBeenCalled();
  });

  it("offers inline model connection when no vision model is configured", async () => {
    const connectModel = vi.fn();
    visionOcrMocks.runPageVisionOcr.mockResolvedValueOnce({
      ok: false,
      cached: false,
      vision_required: true,
      locator: 4,
      bbox_key: "full",
      markdown: "",
      model_used: "",
      page_hash: "xyz",
      applied: false,
      revision: 1,
      message: "No vision model configured.",
    });

    render(
      <PdfVisionOcrBanner
        onConnectModel={connectModel}
        materialId="mat_b4_2"
        locator={4}
        unitCount={12}
        flaggedPages={[4]}
      />,
    );

    fireEvent.click(screen.getByTestId("pdf-vision-ocr-page-btn"));
    const connect = await screen.findByRole("button", { name: "Configure Vision Model" });
    fireEvent.click(connect);
    expect(connectModel).toHaveBeenCalledOnce();
  });

  it("requires explicit confirmation for <=30p batch OCR and hides batch button for >30p PDFs", async () => {
    visionOcrMocks.runBatchVisionOcr.mockResolvedValueOnce({
      ok: true,
      total: 3,
      succeeded: 3,
      cache_hits: 1,
      vision_required: false,
      revision: 4,
      pages: [],
    });

    const onApplied = vi.fn();
    const { rerender } = render(
      <PdfVisionOcrBanner
        materialId="mat_short"
        locator={2}
        unitCount={20}
        flaggedPages={[2, 7, 14]}
        onApplied={onApplied}
      />,
    );

    // Clicking trigger opens confirmation strip without calling API immediately
    fireEvent.click(screen.getByTestId("pdf-vision-ocr-batch-trigger"));
    expect(visionOcrMocks.runBatchVisionOcr).not.toHaveBeenCalled();
    expect(screen.getByTestId("pdf-vision-ocr-batch-confirm-panel")).toBeTruthy();

    fireEvent.click(screen.getByTestId("pdf-vision-ocr-batch-confirm-btn"));
    await waitFor(() => {
      expect(visionOcrMocks.runBatchVisionOcr).toHaveBeenCalledWith(
        "mat_short",
        expect.objectContaining({ locators: [2, 7, 14] }),
        "ws-r81-b4",
      );
    });
    expect(onApplied).toHaveBeenCalledWith(4);

    // Long PDF (> 30 pages) must never render batch trigger
    rerender(
      <PdfVisionOcrBanner
        materialId="mat_long"
        locator={2}
        unitCount={120}
        flaggedPages={[2, 7, 14]}
      />,
    );
    expect(screen.queryByTestId("pdf-vision-ocr-batch-trigger")).toBeNull();
  });

  it("surfaces text_only + mineru primarily and folds optional parsing engines under Advanced", async () => {
    apiMocks.apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        engine: "text_only",
        image_description_model: null,
        engines: {},
        available_engines: [
          { id: "text_only", name: "Text-only", description: "", needs_local_models: false, available: true },
          { id: "mineru", name: "MinerU", description: "", needs_local_models: true, available: false },
          { id: "docling", name: "Docling", description: "", needs_local_models: true, available: false },
          { id: "markitdown", name: "MarkItDown", description: "", needs_local_models: false, available: true },
          { id: "tika", name: "Tika", description: "", needs_local_models: false, available: false },
        ],
        readiness: {},
        installable: ["mineru", "docling", "markitdown"],
        mineru: { api_token_set: false },
      }),
    });

    render(<DocumentParsingSettingsPage />);
    expect(await screen.findByTestId("parsing-engine-text_only")).toBeTruthy();
    expect(screen.getByTestId("parsing-engine-mineru")).toBeTruthy();
    const details = screen.getByTestId("parsing-advanced-engines") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(screen.getByTestId("parsing-engine-docling")).toBeTruthy();
    expect(screen.getByTestId("parsing-engine-tika")).toBeTruthy();
  });

  it("reuses primary multimodal LLM silently and suppresses Configure Vision Model when vision_model_available is true", async () => {
    visionOcrMocks.getLocalOcrJob.mockResolvedValueOnce({
      material_id: "mat_vlm_reuse",
      status: "idle",
      local_ocr_available: false,
      vision_model_available: true,
      vision_model_source: "primary_llm",
      vision_model_name: "gemini-2.5-flash",
      total: 0,
      processed: 0,
      succeeded: 0,
    });

    render(
      <PdfVisionOcrBanner
        materialId="mat_vlm_reuse"
        locator={3}
        unitCount={424}
        flaggedPages={[3, 4]}
        onConnectModel={vi.fn()}
      />,
    );

    const reusePill = await screen.findByTestId("pdf-vision-ocr-primary-reuse");
    expect(reusePill.textContent).toContain("gemini-2.5-flash");
    expect(screen.queryByRole("button", { name: "Configure Vision Model" })).toBeNull();
  });

  it("shows Configure Vision Model when both local OCR and vision model are unavailable", async () => {
    const onConnect = vi.fn();
    visionOcrMocks.getLocalOcrJob.mockResolvedValueOnce({
      material_id: "mat_no_vlm",
      status: "idle",
      local_ocr_available: false,
      vision_model_available: false,
      vision_model_source: "none",
      vision_model_name: "",
      total: 0,
      processed: 0,
      succeeded: 0,
    });

    render(
      <PdfVisionOcrBanner
        materialId="mat_no_vlm"
        locator={3}
        unitCount={120}
        flaggedPages={[3]}
        onConnectModel={onConnect}
      />,
    );

    const btn = await screen.findByTestId("pdf-vision-ocr-configure-btn");
    fireEvent.click(btn);
    expect(onConnect).toHaveBeenCalledOnce();
  });
});
