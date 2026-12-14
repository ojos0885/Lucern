import { useRef } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const closedLoopMocks = vi.hoisted(() => ({
  smartExtractQuestions: vi.fn(),
  smartCommitQuestions: vi.fn(),
}));

const visionMocks = vi.hoisted(() => ({
  getLocalOcrJob: vi.fn(),
  runPageFormulaHeal: vi.fn(),
  runPageVisionOcr: vi.fn(),
}));

const readingCtxMocks = vi.hoisted(() => ({
  material: null as Record<string, unknown> | null,
  openMaterial: vi.fn(),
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

vi.mock("@/lib/reading-vision-ocr-api", async () => ({
  ...(await vi.importActual("@/lib/reading-vision-ocr-api")),
  ...visionMocks,
}));

vi.mock("@/lib/workspace-scope", async () => ({
  ...(await vi.importActual("@/lib/workspace-scope")),
  activeWorkspaceId: () => "ws-r72",
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => (
    <div data-testid="mock-md">{content}</div>
  ),
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material: readingCtxMocks.material,
    annotations: [],
    loading: false,
    error: null,
    openMaterial: readingCtxMocks.openMaterial,
    closeMaterial: vi.fn(),
    saveMark: vi.fn(),
    removeMark: vi.fn(),
    mergeMark: vi.fn(),
    dismissError: vi.fn(),
    setError: vi.fn(),
    reportViewport: vi.fn(),
  }),
}));

vi.mock("@/components/reading/PdfDocumentView", () => ({
  PdfDocumentView: () => <div data-testid="mock-pdf-viewer">PDF</div>,
}));

vi.mock("@/components/reading/ReadingExtensionBar", () => ({
  ReadingExtensionBar: () => <div data-testid="mock-ext-bar" />,
}));

import { PdfAreaSnipOverlay } from "@/components/reading/PdfAreaSnipOverlay";
import { ReaderPane } from "@/components/reading/ReaderPane";

function SnipHarness() {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  return (
    <div ref={scrollRef} data-testid="snip-scroll">
      <div data-testid="mock-pdf-page" data-reader-unit="7">
        <div data-reader-page-box="true" data-testid="full-pdf-page">
          <canvas width={600} height={800} data-reader-pdf-painted="true" />
        </div>
      </div>
      <PdfAreaSnipOverlay
        scrollRef={scrollRef}
        materialId="mat_scan_1"
        materialTitle="Scanned Textbook"
        snipMode={true}
      />
    </div>
  );
}

function setBounds(testId: string, width: number, height: number) {
  const el = screen.getByTestId(testId);
  vi.spyOn(el, "getBoundingClientRect").mockReturnValue({
    x: 0,
    y: 0,
    left: 0,
    top: 0,
    right: width,
    bottom: height,
    width,
    height,
    toJSON: () => ({}),
  });
  return el;
}

describe("R72 Batch 1 — Scanned PDF Banner & Vision Bridge Fallback", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    readingCtxMocks.material = null;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: vi.fn(),
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((callback, mime) => {
      callback(new Blob(["snip"], { type: mime }));
    });
  });

  it("shows actionable vision-required recovery card and supports inline manual entry with coordinates", async () => {
    closedLoopMocks.smartExtractQuestions
      .mockResolvedValueOnce({
        token: "",
        target: "mistakes",
        source_label: "page-7-snip.png",
        total: 0,
        items: [],
        vision_mode: "vision_required",
        vision_required: true,
        vision_message: "请配置视觉模型或手动补录。",
      })
      .mockResolvedValueOnce({
        token: "tok_manual_1",
        target: "mistakes",
        source_label: "raw_text",
        total: 1,
        items: [
          {
            item_id: "manual_1",
            question: "求 $\\lim_{x\\to 0} \\frac{\\sin x}{x}$",
            question_type: "short_answer",
            options: {},
            correct_answer: "1",
            explanation: "",
            tags: ["极限"],
            page_locator: 7,
          },
        ],
      });

    render(<SnipHarness />);
    const pageEl = setBounds("mock-pdf-page", 500, 800);
    setBounds("full-pdf-page", 500, 800);

    fireEvent.pointerDown(pageEl, { button: 0, clientX: 50, clientY: 160 });
    fireEvent.pointerMove(window, { clientX: 300, clientY: 400 });
    fireEvent.pointerUp(window, { clientX: 300, clientY: 400 });

    fireEvent.click(await screen.findByTestId("snip-harvest-fsrs"));

    await waitFor(() => {
      expect(closedLoopMocks.smartExtractQuestions).toHaveBeenCalledWith(
        expect.objectContaining({
          material_id: "mat_scan_1",
          locator: 7,
          strict_vision: true,
        }),
      );
    });

    const card = await screen.findByTestId("snip-vision-required-card");
    expect(card.textContent).toContain("请配置视觉模型或手动补录");
    const settingsLink = screen.getByTestId("snip-open-vision-settings");
    expect(settingsLink.getAttribute("href")).toBe("/settings/document-parsing");

    fireEvent.change(screen.getByTestId("snip-manual-stem-input"), {
      target: { value: "求 $\\lim_{x\\to 0} \\frac{\\sin x}{x}$" },
    });
    fireEvent.change(screen.getByTestId("snip-manual-answer-input"), {
      target: { value: "1" },
    });
    fireEvent.click(screen.getByTestId("snip-manual-submit-btn"));

    await screen.findByTestId("snip-harvest-preview-card");
    expect(closedLoopMocks.smartExtractQuestions).toHaveBeenLastCalledWith(
      expect.objectContaining({
        material_id: "mat_scan_1",
        locator: 7,
        raw_text: expect.stringContaining("\\sin x"),
      }),
    );
  });

  it.each(["pymupdf+scan_pending", "pdfbackend+scan_pending"])(
    "renders the OCR banner and requests page OCR for %s", async (extractor) => {
      readingCtxMocks.material = {
        material_id: "mat_scan_9",
        filename: "scan.pdf",
        unit: "page",
        unit_count: 12,
        mime: "application/pdf",
        title: "Scanned Notes",
        byte_size: 2048,
        char_count: 0,
        created_at: 1000,
        has_raw_view: true,
        render_mode: "pdf",
        extractor,
        revision: 1,
        annotation_count: 0,
        outline: [],
        outline_text: "",
        unit_refs: [],
      };
      visionMocks.getLocalOcrJob.mockResolvedValue({ local_ocr_available: false });
      visionMocks.runPageFormulaHeal.mockResolvedValue({ ok: true, healed: false });
      visionMocks.runPageVisionOcr.mockResolvedValue({
        ok: true, locator: 1, applied: true, revision: 2, markdown: "Recovered OCR text",
      });

      render(<ReaderPane onClose={() => {}} />);

      expect(await screen.findAllByTestId("pdf-vision-ocr-banner")).toHaveLength(1);
      expect(screen.queryByTestId("scanned-pdf-ocr-banner")).toBeNull();
      expect(visionMocks.runPageFormulaHeal).not.toHaveBeenCalled();
      expect(visionMocks.runPageVisionOcr).not.toHaveBeenCalled();
      fireEvent.click(screen.getByTestId("pdf-vision-ocr-page-btn"));

      await waitFor(() => {
        expect(visionMocks.runPageFormulaHeal).toHaveBeenCalledWith(
          "mat_scan_9", 1, expect.objectContaining({ apply_to_store: true }), "ws-r72",
        );
        expect(visionMocks.runPageVisionOcr).toHaveBeenCalledWith(
          "mat_scan_9", 1, expect.objectContaining({ apply_to_store: true }), "ws-r72",
        );
        expect(readingCtxMocks.openMaterial).toHaveBeenCalledWith("mat_scan_9");
      });
    },
  );
});
