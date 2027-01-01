import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts
        ? Object.entries(opts).reduce(
            (acc, [k, v]) => acc.replaceAll(`{{${k}}}`, String(v)),
            key,
          )
        : key,
    i18n: { language: "zh" },
  }),
}));

const searchMaterialTextMock = vi.fn();
vi.mock("@/lib/reading-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/reading-api")>(
    "@/lib/reading-api",
  );
  return {
    ...actual,
    searchMaterialText: (...args: unknown[]) => searchMaterialTextMock(...args),
  };
});

import {
  buildSourcePageUrl,
  citationOverlayPercent,
} from "@/components/chat/home/CitationPeekDrawer";
import { ReaderSearchBar } from "@/components/reading/ReaderSearchBar";
import { clampPdfZoom, stepPdfZoom } from "@/lib/reading-zoom";

describe("R83 Batch B reading & citation UX", () => {
  beforeEach(() => {
    searchMaterialTextMock.mockReset();
  });

  it("computes normalised bbox percentages and rejects unscaled PDF point rects", () => {
    expect(citationOverlayPercent([100, 200, 500, 400], "normalised")).toEqual({
      left: 10,
      top: 20,
      width: 40,
      height: 20,
    });
    expect(citationOverlayPercent([0.1, 0.2, 0.6, 0.5], undefined)).toEqual({
      left: 10,
      top: 20,
      width: 50,
      height: 30,
    });
    // Raw PDF points without page dims should not be misdrawn
    expect(citationOverlayPercent([72, 100, 540, 220], undefined)).toBeNull();
    expect(
      buildSourcePageUrl(
        {
          key: "k1",
          kbName: "calc-kb",
          documentKey: "ch1.pdf",
          digest: "abc123",
          title: "Calculus",
          materialId: "m1",
          page: 5,
          readerPage: 5,
          printedPage: null,
          hasPrintedPage: false,
          excerpt: "",
          quote: "",
          locatorOnly: false,
        },
        6,
      ),
    ).toBe(
      "/api/knowledge-bases/calc-kb/source-page?source_path=ch1.pdf&page=6&source_hash=abc123",
    );
  });

  it("clamps and steps PDF zoom cleanly within 75%..225%", () => {
    expect(clampPdfZoom(0.2)).toBe(0.75);
    expect(clampPdfZoom(5)).toBe(2.25);
    expect(stepPdfZoom(1, 1)).toBe(1.15);
    expect(stepPdfZoom(1, -1)).toBe(0.9);
    expect(stepPdfZoom(2.25, 1)).toBe(2.25);
  });

  it("runs full-document search, jumps across hits, and surfaces scan notice on empty hits", async () => {
    searchMaterialTextMock.mockResolvedValueOnce({
      query: "Fourier",
      total_hits: 2,
      truncated: false,
      empty_text_pages_count: 0,
      unit_count: 200,
      hits: [
        { locator: 12, match_index: 0, match_text: "Fourier", snippet: "...Fourier series..." },
        { locator: 148, match_index: 0, match_text: "Fourier", snippet: "...Fourier transform..." },
      ],
    });
    const onJump = vi.fn();
    render(
      <ReaderSearchBar
        materialId="mat-1"
        open
        onClose={vi.fn()}
        onJumpToHit={onJump}
      />,
    );

    const input = screen.getByTestId("pdf-search-input");
    fireEvent.change(input, { target: { value: "Fourier" } });
    expect(input).toHaveAccessibleName("Search across all pages…");
    await waitFor(() =>
      expect(screen.getByTestId("pdf-search-count").textContent).toBe("1 / 2"),
    );
    expect(onJump).toHaveBeenCalledWith(
      expect.objectContaining({ locator: 12, match_text: "Fourier" }),
    );

    fireEvent.click(screen.getByTestId("pdf-search-next"));
    expect(screen.getByTestId("pdf-search-count").textContent).toBe("2 / 2");
    expect(onJump).toHaveBeenLastCalledWith(
      expect.objectContaining({ locator: 148, match_text: "Fourier" }),
    );

    searchMaterialTextMock.mockResolvedValueOnce({
      query: "scannedOnly",
      total_hits: 0,
      truncated: false,
      empty_text_pages_count: 42,
      unit_count: 50,
      hits: [],
    });
    fireEvent.change(input, { target: { value: "scannedOnly" } });
    await waitFor(() =>
      expect(screen.getByTestId("pdf-search-scan-notice")).toBeTruthy(),
    );
  });
});
