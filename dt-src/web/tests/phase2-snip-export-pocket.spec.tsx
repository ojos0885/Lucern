import { useRef } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const closedLoopMocks = vi.hoisted(() => ({
  smartExtractQuestions: vi.fn(),
  smartCommitQuestions: vi.fn(),
}));

const exportApiMocks = vi.hoisted(() => ({
  downloadPracticeExport: vi.fn(),
  fetchPracticeExportFilters: vi.fn(),
  fetchPracticeWorksheet: vi.fn(),
  pushPracticeToAnkiConnect: vi.fn(),
  startPocketCompanion: vi.fn(),
  stopPocketCompanion: vi.fn(),
  getPocketCompanionStatus: vi.fn(),
  pollPocketScratchpads: vi.fn(),
}));

const pageRepairMocks = vi.hoisted(() => ({
  getPageRepairContext: vi.fn(),
  pageRepairImage: vi.fn(),
  getPageRepair: vi.fn(),
  preparePageRepair: vi.fn(),
  changePageRepair: vi.fn(),
}));

const notify = vi.hoisted(() => vi.fn());
vi.mock("@/lib/notifications", () => ({ notify }));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/closed-loop-api", async () => ({
  ...(await vi.importActual("@/lib/closed-loop-api")),
  smartExtractQuestions: closedLoopMocks.smartExtractQuestions,
  smartCommitQuestions: closedLoopMocks.smartCommitQuestions,
}));

vi.mock("@/lib/practice-export-api", () => ({
  downloadPracticeExport: exportApiMocks.downloadPracticeExport,
  fetchPracticeExportFilters: exportApiMocks.fetchPracticeExportFilters,
  fetchPracticeWorksheet: exportApiMocks.fetchPracticeWorksheet,
  pushPracticeToAnkiConnect: exportApiMocks.pushPracticeToAnkiConnect,
  startPocketCompanion: exportApiMocks.startPocketCompanion,
  stopPocketCompanion: exportApiMocks.stopPocketCompanion,
  getPocketCompanionStatus: exportApiMocks.getPocketCompanionStatus,
  pollPocketScratchpads: exportApiMocks.pollPocketScratchpads,
  listObsidianVaults: vi.fn().mockResolvedValue({ vaults: [] }),
  syncObsidianVault: vi.fn().mockResolvedValue({ synced: true }),
}));

vi.mock("@/lib/page-repair-api", async () => ({
  ...(await vi.importActual("@/lib/page-repair-api")),
  getPageRepairContext: pageRepairMocks.getPageRepairContext,
  pageRepairImage: pageRepairMocks.pageRepairImage,
  getPageRepair: pageRepairMocks.getPageRepair,
  preparePageRepair: pageRepairMocks.preparePageRepair,
  changePageRepair: pageRepairMocks.changePageRepair,
}));

vi.mock("@/lib/workspace-scope", async () => ({
  ...(await vi.importActual("@/lib/workspace-scope")),
  activeWorkspaceId: () => "ws-test",
}));

vi.mock("@/lib/recovery-principal", () => ({
  recoveryPrincipal: () => "owner-test",
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => (
    <div data-testid="mock-md">{content}</div>
  ),
}));

import { PdfAreaSnipOverlay } from "@/components/reading/PdfAreaSnipOverlay";
import PageCorrectionPanel from "@/components/reading/PageCorrectionPanel";
import { PracticeExportModal } from "@/components/learning/practice/PracticeExportModal";
import { PocketCompanionModal } from "@/components/learning/practice/PocketCompanionModal";
import { READER_ASK_EVENT } from "@/components/reading/reading-actions-context";
import { shouldAllowHoverPeek } from "@/lib/pdf-hover-peek";
import type { MaterialDetail } from "@/lib/reading-api";

function SnipHarness({
  snipMode = true,
  painted = true,
  materialTitle = "Calculus Vol.1",
  onSaveExcerpt = async () => true,
  onSnipActivityChange,
}: {
  snipMode?: boolean;
  painted?: boolean;
  materialTitle?: string;
  onSaveExcerpt?: (payload: unknown) => Promise<boolean>;
  onSnipActivityChange?: (active: boolean) => void;
}) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  return (
    <div ref={scrollRef} data-testid="snip-scroll">
      <div
        data-testid="mock-pdf-page"
        data-reader-unit="42"
      >
        <div data-reader-page-box="true" data-testid="full-pdf-page">
          <canvas width={600} height={800} data-reader-pdf-painted={painted || undefined} />
        </div>
      </div>
      <PdfAreaSnipOverlay
        scrollRef={scrollRef}
        materialId="mat_calc_1"
        materialTitle={materialTitle}
        snipMode={snipMode}
        onSaveExcerpt={onSaveExcerpt}
        onSnipActivityChange={onSnipActivityChange}
      />
    </div>
  );
}

function setViewportBounds(testId: string, left: number, top: number, width: number, height: number) {
  const node = screen.getByTestId(testId);
  vi.spyOn(node, "getBoundingClientRect").mockReturnValue({
    x: left,
    y: top,
    left,
    top,
    right: left + width,
    bottom: top + height,
    width,
    height,
    toJSON: () => ({}),
  });
  return node;
}

describe("Phase 2 — Area Snip, Export Worksheet & TARN Pocket", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    URL.createObjectURL = vi.fn(() => "blob:mock-url");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: vi.fn(),
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(cb => cb(new Blob(["snip"], { type: "image/png" })));
  });

  it("captures coordinate-grounded PDF area snip and supports Ask Companion + Harvest to FSRS", async () => {
    closedLoopMocks.smartExtractQuestions.mockResolvedValue({
      token: "tok_snip_1",
      target: "mistakes",
      source_label: "page-42-snip.png",
      total: 1,
      items: [
        {
          item_id: "item_1",
          question: "Evaluate $\\int_0^1 2x dx$",
          question_type: "short_answer",
          options: {},
          correct_answer: "1",
          explanation: "x^2 from 0 to 1",
          tags: ["calculus"],
        },
      ],
    });
    closedLoopMocks.smartCommitQuestions.mockResolvedValue({
      imported_count: 1,
      entry_ids: [101],
      target: "mistakes",
      synced_mastery_kps: ["calculus"],
    });

    render(<SnipHarness />);
    const pageEl = setViewportBounds("mock-pdf-page", 0, 0, 500, 800);
    setViewportBounds("full-pdf-page", 0, 0, 500, 800);

    // 1. Marquee drag -> Ask Companion dispatches READER_ASK_EVENT with image attachment
    const askEvents: CustomEvent[] = [];
    const listener = (e: Event) => askEvents.push(e as CustomEvent);
    window.addEventListener(READER_ASK_EVENT, listener);

    fireEvent.pointerDown(pageEl, { button: 0, clientX: 50, clientY: 160 });
    fireEvent.pointerMove(window, { clientX: 300, clientY: 400 });
    fireEvent.pointerUp(window, { clientX: 300, clientY: 400 });

    const askBtn = await screen.findByTestId("snip-ask-companion");
    fireEvent.click(askBtn);

    expect(askEvents).toHaveLength(1);
    expect(askEvents[0].detail.locator).toBe(42);
    expect(askEvents[0].detail.attachments?.[0]?.mime_type).toBe("image/png");
    expect(askEvents[0].detail.attachments?.[0]?.base64).toBe("c25pcA==");
    window.removeEventListener(READER_ASK_EVENT, listener);

    // 2. Marquee drag -> Harvest opens 1-second preview confirm card -> allow editing answer & target before commit
    fireEvent.pointerDown(pageEl, { button: 0, clientX: 50, clientY: 160 });
    fireEvent.pointerUp(window, { clientX: 300, clientY: 400 });

    const harvestBtn = await screen.findByTestId("snip-harvest-fsrs");
    fireEvent.click(harvestBtn);

    await screen.findByTestId("snip-harvest-preview-card");
    expect(closedLoopMocks.smartCommitQuestions).not.toHaveBeenCalled();

    fireEvent.change(screen.getByTestId("snip-answer-input-item_1"), {
      target: { value: "1 (verified)" },
    });
    fireEvent.click(screen.getByTestId("snip-target-bank"));
    fireEvent.click(screen.getByTestId("snip-harvest-confirm-btn"));

    await waitFor(() =>
      expect(closedLoopMocks.smartCommitQuestions).toHaveBeenCalledWith({
        token: "tok_snip_1",
        selected_ids: ["item_1"],
        target: "bank",
        overrides: [
          {
            item_id: "item_1",
            correct_answer: "1 (verified)",
            material_id: "mat_calc_1",
            material_title: "Calculus Vol.1",
            page_locator: 42,
            bbox: [100, 200, 600, 500],
          },
        ],
      }),
    );
  });

  it("opens the offline sample card with the selected page and bitmap without requesting recognition", async () => {
    const received = vi.fn();
    window.addEventListener("lucern:sample-formula-snip", received);
    try {
      render(<SnipHarness snipMode={false} materialTitle="[Sample] Calculus" />);
      const page = setViewportBounds("mock-pdf-page", 0, 0, 500, 800);
      setViewportBounds("full-pdf-page", 0, 0, 500, 800);
      fireEvent.pointerDown(page, { altKey: true, button: 0, clientX: 50, clientY: 160 });
      fireEvent.pointerUp(window, { clientX: 300, clientY: 400 });
      fireEvent.click(await screen.findByTestId("snip-harvest-fsrs"));
      expect(received).toHaveBeenCalledOnce();
      expect(received.mock.calls[0][0].detail).toEqual({
        locator: 42, imageDataUrl: "data:image/png;base64,c25pcA==", ts: expect.any(Number),
      });
      expect(closedLoopMocks.smartExtractQuestions).not.toHaveBeenCalled();
      expect(closedLoopMocks.smartCommitQuestions).not.toHaveBeenCalled();
    } finally {
      window.removeEventListener("lucern:sample-formula-snip", received);
    }
  });

  it("does not send a placeholder image before the PDF finishes rendering", async () => {
    render(<SnipHarness painted={false} />);
    const page = setViewportBounds("mock-pdf-page", 0, 0, 500, 800);
    setViewportBounds("full-pdf-page", 0, 0, 500, 800);

    fireEvent.pointerDown(page, { button: 0, clientX: 50, clientY: 160 });
    fireEvent.pointerUp(window, { clientX: 300, clientY: 400 });

    expect(screen.queryByTestId("snip-ask-companion")).not.toBeInTheDocument();
    await waitFor(() => expect(notify).toHaveBeenCalledWith("Still loading…", { tone: "info" }));
  });

  it("clips a fit-text selection to the visible page and keeps a failed excerpt available to retry", async () => {
    const save = vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    render(<SnipHarness onSaveExcerpt={save} />);
    const page = setViewportBounds("mock-pdf-page", 100, 150, 400, 400);
    setViewportBounds("full-pdf-page", 0, 0, 600, 800);

    fireEvent.pointerDown(page, { button: 0, clientX: 220, clientY: 240 });
    fireEvent.pointerUp(window, { clientX: 15, clientY: 50 });
    const button = await screen.findByTestId("snip-save-excerpt");
    fireEvent.click(button);

    await waitFor(() => expect(notify).toHaveBeenCalledWith(
      "That annotation could not be saved.", { tone: "error" },
    ));
    expect(save).toHaveBeenCalledWith({
      locator: 42,
      rects: [[100 / 600, 150 / 800, 220 / 600, 240 / 800]],
      bbox: [167, 188, 367, 300],
    });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    await waitFor(() => expect(button).not.toBeInTheDocument());
  });

  it("renders visual 4-edge drag-handle crop box in PageCorrectionPanel synced with numeric inputs", async () => {
    pageRepairMocks.getPageRepairContext.mockResolvedValue({
      revision: 1,
      text: "Sample formula",
      view: { rotation: 0, crop: [0.1, 0.15, 0.9, 0.85] },
      revisions: [],
      tasks: [],
    });
    pageRepairMocks.pageRepairImage.mockResolvedValue(
      new Blob(["png"], { type: "image/png" }),
    );

    const material = {
      material_id: "a".repeat(16),
      title: "Linear Algebra",
      render_mode: "pdf",
      unit_count: 120,
      revision: 1,
    } as MaterialDetail;

    render(
      <PageCorrectionPanel
        material={material}
        locator={12}
        onNavigate={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    const cropBox = await screen.findByTestId("visual-crop-box");
    expect(cropBox).toHaveStyle({ left: "10%", top: "15%" });
    expect(screen.getByTestId("crop-handle-left")).toBeInTheDocument();
    expect(screen.getByTestId("crop-handle-bottom")).toBeInTheDocument();
  });

  it("renders dual-section A4 Redo Worksheet with material/KC filters and triggers AnkiConnect export", async () => {
    exportApiMocks.fetchPracticeExportFilters.mockResolvedValue({
      materials: [{ id: "mat_la", title: "Linear Algebra", count: 5 }],
      kcs: [{ tag: "linalg.determinant", count: 3 }],
    });
    exportApiMocks.pushPracticeToAnkiConnect.mockResolvedValue({
      deck_name: "TARN · Spaced Review",
      added: 2,
      duplicates_or_skipped: 0,
      total: 2,
    });
    exportApiMocks.fetchPracticeWorksheet.mockResolvedValue({
      total: 1,
      items: [
        {
          id: 7,
          question: "Compute $\\det(I_3)$",
          question_type: "short_answer",
          options: {},
          correct_answer: "1",
          explanation: "Product of diagonal entries is $1 \\cdot 1 \\cdot 1 = 1$.",
          user_answer: "3",
          kc_tag: "linalg.determinant",
          citation: "Linear Algebra · p.18",
          lapses: 1,
          is_mistake: true,
        },
      ],
    });

    render(<PracticeExportModal open={true} onClose={vi.fn()} />);

    const matSelect = await screen.findByTestId("export-material-select");
    fireEvent.click(matSelect);
    const matOption = await screen.findByRole("option", { name: /Linear Algebra/i });
    fireEvent.click(matOption);

    fireEvent.click(screen.getByTestId("export-tab-sync"));
    fireEvent.click(screen.getByTestId("export-ankiconnect-btn"));
    await waitFor(() =>
      expect(exportApiMocks.pushPracticeToAnkiConnect).toHaveBeenCalledWith(
        expect.objectContaining({ material_id: "mat_la" }),
        undefined,
      ),
    );

    fireEvent.click(screen.getByTestId("export-tab-export"));
    fireEvent.click(screen.getByTestId("export-worksheet-btn"));
    const preview = await screen.findByTestId("worksheet-print-preview");
    expect(preview).toHaveTextContent("Compute $\\det(I_3)$");
    expect(screen.getByTestId("worksheet-answer-key-section")).toHaveTextContent(
      "Linear Algebra · p.18",
    );
  });

  it("starts TARN Pocket QR companion, allows NIC switching, and stops LAN listener on disconnect", async () => {
    exportApiMocks.getPocketCompanionStatus.mockResolvedValue({
      running: false,
      paired: false,
      pair_url: null,
      qr_svg: null,
      lan_ip: null,
      available_ips: [],
      port: null,
      expires_at: null,
      pending_scratchpads: 0,
    });
    exportApiMocks.startPocketCompanion.mockResolvedValue({
      running: true,
      paired: false,
      pair_url: "http://192.168.1.20:54321/p/secret_token",
      qr_svg: "<svg data-qr='1'></svg>",
      lan_ip: "192.168.1.20",
      available_ips: [
        { ip: "192.168.1.20", label: "LAN / Wi-Fi", recommended: true, is_virtual: false },
        { ip: "172.24.0.1", label: "Private 172.x", recommended: false, is_virtual: true },
      ],
      port: 54321,
      expires_at: Math.floor(Date.now() / 1000) + 1800,
      pending_scratchpads: 0,
    });
    exportApiMocks.stopPocketCompanion.mockResolvedValue({
      running: false,
      paired: false,
      pair_url: null,
      qr_svg: null,
      lan_ip: null,
      port: null,
      expires_at: null,
      pending_scratchpads: 0,
    });

    const onClose = vi.fn();
    render(<PocketCompanionModal open={true} onClose={onClose} />);

    await screen.findByTestId("pocket-qr-svg");
    const nicSelect = screen.getByTestId("pocket-nic-select");
    fireEvent.change(nicSelect, { target: { value: "172.24.0.1" } });
    await waitFor(() =>
      expect(exportApiMocks.startPocketCompanion).toHaveBeenCalledWith(
        "zh",
        undefined,
        "172.24.0.1",
        expect.objectContaining({ forceTakeover: false }),
      ),
    );
    expect(screen.getByTestId("pocket-troubleshoot-drawer")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("pocket-disconnect-btn"));
    await waitFor(() =>
      expect(exportApiMocks.stopPocketCompanion).toHaveBeenCalled(),
    );
    expect(onClose).toHaveBeenCalled();
  });

  it("suppresses hover peek during Alt+Drag or active marquee snip and dismisses open hover card immediately", async () => {
    expect(
      shouldAllowHoverPeek({
        inkMode: false,
        snipMode: false,
        hoverPeekEnabled: true,
        pointerType: "mouse",
        altKey: true,
      }),
    ).toBe(false);
    expect(
      shouldAllowHoverPeek({
        inkMode: false,
        snipMode: false,
        hoverPeekEnabled: true,
        pointerType: "mouse",
        snipActive: true,
      }),
    ).toBe(false);
    expect(
      shouldAllowHoverPeek({
        inkMode: false,
        snipMode: false,
        hoverPeekEnabled: true,
        pointerType: "mouse",
        altKey: false,
        snipActive: false,
      }),
    ).toBe(true);

    const onSnipActivityChange = vi.fn();
    render(
      <SnipHarness
        snipMode={false}
        onSnipActivityChange={onSnipActivityChange}
      />,
    );
    const page = setViewportBounds("mock-pdf-page", 0, 0, 500, 800);
    setViewportBounds("full-pdf-page", 0, 0, 500, 800);

    fireEvent.pointerDown(page, { altKey: true, button: 0, clientX: 40, clientY: 120 });
    await waitFor(() => expect(onSnipActivityChange).toHaveBeenCalledWith(true));
    fireEvent.pointerUp(window, { clientX: 240, clientY: 320 });
    const snipBar = await screen.findByTestId("pdf-area-snip-bar");
    const buttons = snipBar.querySelectorAll("button");
    fireEvent.click(buttons[buttons.length - 1]);
    await waitFor(() => expect(onSnipActivityChange).toHaveBeenLastCalledWith(false));
  });
});
