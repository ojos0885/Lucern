import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useSectionHeaderSpan } from "@/components/reading/workspace/useSectionHeaderSpan";
import { resolveSectionPageRange } from "@/lib/search-scope";
import type { MaterialDetail } from "@/lib/reading-api";

const getMaterialSectionSpan = vi.fn();

vi.mock("@/lib/reading-api", async (importOriginal) => ({
  ...(await importOriginal<Record<string, unknown>>()),
  getMaterialSectionSpan: (...args: unknown[]) => getMaterialSectionSpan(...args),
}));

function material(overrides: Partial<MaterialDetail> = {}): MaterialDetail {
  return {
    material_id: "e9bc46d0663bf591",
    title: "Calculus",
    filename: "MIT微积分.pdf",
    unit: "page",
    unit_count: 706,
    mime: "application/pdf",
    render_mode: "pdf",
    has_raw_view: true,
    outline: [],
    ...overrides,
  } as MaterialDetail;
}

describe("section span from the running header", () => {
  beforeEach(() => {
    getMaterialSectionSpan.mockReset();
  });

  it("uses the server's span for the page the reader sits on", async () => {
    getMaterialSectionSpan.mockResolvedValue({
      start: 22,
      end: 27,
      label: "0.2",
      method: "running_header",
    });

    const { result } = renderHook(() => useSectionHeaderSpan(material(), 23));

    await waitFor(() => expect(result.current).toEqual({ pageFrom: 22, pageTo: 27 }));
    expect(getMaterialSectionSpan).toHaveBeenCalledWith(
      "e9bc46d0663bf591",
      23,
      expect.anything(),
    );
  });

  it("stays unresolved when the document does not name the section", async () => {
    // Front matter, or a book whose header never repeats: the hook must not
    // invent a span, because the caller would then answer pages nobody chose.
    getMaterialSectionSpan.mockResolvedValue(null);

    const { result } = renderHook(() => useSectionHeaderSpan(material(), 1));

    await waitFor(() => expect(getMaterialSectionSpan).toHaveBeenCalled());
    expect(result.current).toBeNull();
  });

  it("does not ask for non-page units", () => {
    const { result } = renderHook(() =>
      useSectionHeaderSpan(material({ unit: "chapter" }), 3),
    );

    expect(getMaterialSectionSpan).not.toHaveBeenCalled();
    expect(result.current).toBeNull();
  });

  it("ranks the header span above the single page, below a real outline", () => {
    const header = { pageFrom: 22, pageTo: 27 };
    expect(
      resolveSectionPageRange({
        outline: [],
        locator: 23,
        unitCount: 706,
        headerRange: header,
      }),
    ).toEqual(header);

    // A usable outline still wins: it is the document's declared structure.
    const outline = [
      { locator: 20, title: "0.2 The Changing Slope", level: 1, synthesised: false },
      { locator: 28, title: "0.3 The Exponential", level: 1, synthesised: false },
    ];
    expect(
      resolveSectionPageRange({
        outline,
        locator: 23,
        unitCount: 706,
        headerRange: header,
      }),
    ).toEqual({ pageFrom: 20, pageTo: 27 });
  });
});

it("does not expose the old page span while a different page or non-page material is visible", async () => {
  getMaterialSectionSpan.mockReset().mockResolvedValueOnce({ start: 22, end: 27 });
  const { result, rerender } = renderHook(({ book, page }) => useSectionHeaderSpan(book, page), {
    initialProps: { book: material(), page: 23 },
  });
  await waitFor(() => expect(result.current).toEqual({ pageFrom: 22, pageTo: 27 }));
  rerender({ book: material(), page: 40 });
  expect(result.current).toBeNull();
  rerender({ book: material({ unit: "chapter" }), page: 40 });
  expect(result.current).toBeNull();
});

it("ignores a header response from the material left behind", async () => {
  let oldResult!: (value: unknown) => void;
  let currentResult!: (value: unknown) => void;
  getMaterialSectionSpan.mockReset()
    .mockImplementationOnce(() => new Promise(resolve => { oldResult = resolve; }))
    .mockImplementationOnce(() => new Promise(resolve => { currentResult = resolve; }));
  const { result, rerender } = renderHook(({ book }) => useSectionHeaderSpan(book, 23), {
    initialProps: { book: material() },
  });
  await waitFor(() => expect(getMaterialSectionSpan).toHaveBeenCalledTimes(1));
  rerender({ book: material({ material_id: "different-book" }) });
  await waitFor(() => expect(getMaterialSectionSpan).toHaveBeenCalledTimes(2));
  await act(async () => oldResult({ start: 22, end: 27 }));
  expect(result.current).toBeNull();
  await act(async () => currentResult({ start: 20, end: 24 }));
  expect(result.current).toEqual({ pageFrom: 20, pageTo: 24 });
});
