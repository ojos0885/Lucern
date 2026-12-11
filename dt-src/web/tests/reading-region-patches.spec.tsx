import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const patchClientMocks = vi.hoisted(() => ({
  listPageRegionPatches: vi.fn(),
  refinePageRegionPatch: vi.fn(),
  decidePageRegionPatch: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const template = typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
      return template.replace(/\{\{(\w+)\}\}/g, (_, k) => String(opts?.[k] ?? k));
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => "ws-m9-b1",
}));

vi.mock("@/features/reading-patches/transport/region-patches-client", () => ({
  listPageRegionPatches: patchClientMocks.listPageRegionPatches,
  refinePageRegionPatch: patchClientMocks.refinePageRegionPatch,
  decidePageRegionPatch: patchClientMocks.decidePageRegionPatch,
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => (
    <span data-testid="mock-katex-math" className="katex-rendered">
      {text}
    </span>
  ),
}));

import {
  clearPdfRegionPatchCache,
  PdfRegionPatchOverlay,
} from "@/features/reading-patches/components/PdfRegionPatchOverlay";

function makePatch(overrides: Record<string, unknown> = {}) {
  return {
    patch_id: "patch_formula_1",
    material_id: "mat_1",
    source_sha256: "deadbeef",
    locator: 2,
    region_kind: "formula" as const,
    bbox: [0.1, 0.2, 0.8, 0.35] as [number, number, number, number],
    anchor_block_hashes: ["abc123"],
    original_excerpt: "f .x/ D 3x + ???",
    repaired_markdown: "",
    anomaly_score_before: 0.65,
    anomaly_score_after: 0,
    ocr_bucket: "formula_review",
    ocr_bucket_prob: 0.88,
    status: "detected" as const,
    model_used: "",
    applied_revision: 0,
    created_at: 1000,
    updated_at: 1000,
    ...overrides,
  };
}

describe("M9-B1 — PdfRegionPatchOverlay", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clearPdfRegionPatchCache();
  });

  it("renders warning highlight box without #FFDD00, opens z-popover comparison card with KaTeX, refines, confirms, reverts, dismisses, and closes on Esc", async () => {
    const detectedPatch = makePatch();
    const pendingPatch = makePatch({
      status: "pending_review",
      repaired_markdown: "$$f(x) = 3x + 1$$",
      anomaly_score_after: 0.0,
      model_used: "vlm-260dpi",
    });
    const confirmedPatch = makePatch({
      status: "confirmed",
      repaired_markdown: "$$f(x) = 3x + 1$$",
      applied_revision: 2,
    });
    const revertedPatch = makePatch({
      status: "reverted",
      repaired_markdown: "$$f(x) = 3x + 1$$",
      applied_revision: 0,
    });

    patchClientMocks.listPageRegionPatches.mockResolvedValueOnce({
      material_id: "mat_1",
      locator: 2,
      revision: 1,
      base_revision: 1,
      patches: [detectedPatch],
    });
    patchClientMocks.refinePageRegionPatch.mockResolvedValueOnce({
      ok: true,
      cached: false,
      vision_required: false,
      patch: pendingPatch,
    });
    patchClientMocks.decidePageRegionPatch
      .mockResolvedValueOnce({
        ok: true,
        action: "confirm",
        revision: 2,
        applied: true,
        fts_reindexed: true,
        glossary_entry_count: 3,
        patch: confirmedPatch,
      })
      .mockResolvedValueOnce({
        ok: true,
        action: "revert",
        revision: 3,
        applied: true,
        fts_reindexed: true,
        glossary_entry_count: 2,
        patch: revertedPatch,
      });

    const onApplied = vi.fn();
    const { container } = render(
      <PdfRegionPatchOverlay
        materialId="mat_1"
        locator={2}
        workspaceId="ws-m9-b1"
        onApplied={onApplied}
      />,
    );

    const boxBtn = await screen.findByTestId("region-patch-box-patch_formula_1");
    expect(boxBtn.className).toContain("bg-warning-surface");
    expect(boxBtn.className).toContain("border-warning");
    expect(boxBtn.className).toContain("min-h-[44px]");
    expect(boxBtn.className).not.toMatch(/\bw-/);
    expect(container.innerHTML.toLowerCase()).not.toContain("#ffdd00");

    // Click highlight box -> open z-popover comparison card
    fireEvent.click(boxBtn);
    const card = await screen.findByTestId("region-patch-comparison-card");
    expect(card.className).toContain("z-popover");
    expect(screen.getByTestId("region-patch-original-excerpt").textContent).toContain("f .x/ D 3x");

    // Esc key (non-IME) closes card, and IME composing Esc is ignored
    fireEvent.keyDown(window, { key: "Escape", isComposing: true });
    expect(screen.queryByTestId("region-patch-comparison-card")).not.toBeNull();
    fireEvent.keyDown(window, { key: "Escape", isComposing: false });
    expect(screen.queryByTestId("region-patch-comparison-card")).toBeNull();

    // Re-open and trigger VLM refine
    fireEvent.click(boxBtn);
    const refineBtn = await screen.findByTestId("region-patch-refine-btn");
    expect(refineBtn.className).toContain("min-h-[44px]");
    expect(refineBtn.className).not.toMatch(/\bw-/);
    fireEvent.click(refineBtn);

    await waitFor(() => {
      expect(patchClientMocks.refinePageRegionPatch).toHaveBeenCalledWith(
        "mat_1",
        2,
        expect.objectContaining({ patch_id: "patch_formula_1", dpi: 260 }),
        "ws-m9-b1",
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      );
    });

    // KaTeX preview renders repaired markdown
    const katexPreview = await screen.findByTestId("mock-katex-math");
    expect(katexPreview.textContent).toContain("$$f(x) = 3x + 1$$");

    // Confirm and sync
    const confirmBtn = screen.getByTestId("region-patch-confirm-btn");
    expect(confirmBtn.className).toContain("min-h-[44px]");
    expect(confirmBtn.className).not.toMatch(/\bw-/);
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(patchClientMocks.decidePageRegionPatch).toHaveBeenCalledWith(
        "mat_1",
        2,
        "patch_formula_1",
        expect.objectContaining({ action: "confirm", expected_revision: 1 }),
        "ws-m9-b1",
      );
    });
    expect(onApplied).toHaveBeenCalledWith(2);

    // Independent revert
    const revertBtn = await screen.findByTestId("region-patch-revert-btn");
    expect(revertBtn.className).toContain("min-h-[44px]");
    expect(revertBtn.className).not.toMatch(/\bw-/);
    fireEvent.click(revertBtn);

    await waitFor(() => {
      expect(patchClientMocks.decidePageRegionPatch).toHaveBeenCalledWith(
        "mat_1",
        2,
        "patch_formula_1",
        expect.objectContaining({ action: "revert", expected_revision: 2 }),
        "ws-m9-b1",
      );
    });
    expect(onApplied).toHaveBeenCalledWith(3);
    expect(screen.queryByTestId("region-patch-box-patch_formula_1")).toBeNull();
  });

  it("supports dismiss action without mutating store revision", async () => {
    const patch = makePatch({ patch_id: "patch_dismiss_1" });
    patchClientMocks.listPageRegionPatches.mockResolvedValueOnce({
      material_id: "mat_1",
      locator: 2,
      revision: 1,
      base_revision: 1,
      patches: [patch],
    });
    patchClientMocks.decidePageRegionPatch.mockResolvedValueOnce({
      ok: true,
      action: "dismiss",
      revision: 1,
      applied: false,
      fts_reindexed: false,
      glossary_entry_count: 0,
      patch: makePatch({ patch_id: "patch_dismiss_1", status: "dismissed" }),
    });

    const onApplied = vi.fn();
    render(<PdfRegionPatchOverlay materialId="mat_1" locator={2} onApplied={onApplied} />);

    fireEvent.click(await screen.findByTestId("region-patch-box-patch_dismiss_1"));
    const dismissBtn = await screen.findByTestId("region-patch-dismiss-btn");
    expect(dismissBtn.className).toContain("min-h-[44px]");
    fireEvent.click(dismissBtn);

    await waitFor(() => {
      expect(patchClientMocks.decidePageRegionPatch).toHaveBeenCalledWith(
        "mat_1",
        2,
        "patch_dismiss_1",
        { action: "dismiss", expected_revision: 1 },
        "ws-m9-b1",
      );
    });
    expect(onApplied).not.toHaveBeenCalled();
    expect(screen.queryByTestId("region-patch-box-patch_dismiss_1")).toBeNull();
  });

  it("clamps popover left position on 390px viewports and uses motion-safe:animate-spin while refining", async () => {
    const prevInnerWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      writable: true,
      value: 390,
    });
    try {
      const rightColPatch = makePatch({
        patch_id: "patch_right_col",
        bbox: [0.55, 0.2, 0.9, 0.35],
      });
      patchClientMocks.listPageRegionPatches.mockResolvedValueOnce({
        material_id: "mat_1",
        locator: 2,
        revision: 1,
        base_revision: 1,
        patches: [rightColPatch],
      });
      let resolveRefine!: (val: unknown) => void;
      patchClientMocks.refinePageRegionPatch.mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveRefine = resolve;
          }),
      );

      render(<PdfRegionPatchOverlay materialId="mat_1" locator={2} />);

      fireEvent.click(await screen.findByTestId("region-patch-box-patch_right_col"));
      const card = await screen.findByTestId("region-patch-comparison-card");
      const leftPct = parseFloat(card.style.left);
      expect(leftPct).toBeLessThanOrEqual(5);
      expect(card.style.maxWidth).toBe("min(460px, calc(100% - 1rem))");
      expect(card.className).toContain("right-2");
      expect(card.className).toContain("sm:right-auto");

      const refineBtn = screen.getByTestId("region-patch-refine-btn");
      fireEvent.click(refineBtn);
      const svg = refineBtn.querySelector("svg");
      expect(svg?.getAttribute("class") || "").toContain("motion-safe:animate-spin");

      resolveRefine({
        ok: true,
        cached: false,
        vision_required: false,
        patch: makePatch({
          patch_id: "patch_right_col",
          bbox: [0.55, 0.2, 0.9, 0.35],
          status: "pending_review",
          repaired_markdown: "$$y = mx + b$$",
        }),
      });
      await screen.findByTestId("mock-katex-math");
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        writable: true,
        value: prevInnerWidth,
      });
    }
  });
});
