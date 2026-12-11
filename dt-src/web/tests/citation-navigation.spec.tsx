import { StrictMode } from "react";
import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { takeReaderTarget } from "@/lib/reader-target";
import { useCitationDocumentJump, useReaderHandoff } from "@/components/reading/workspace/useCitationNavigation";

vi.mock("@/lib/reader-target", () => ({ takeReaderTarget: vi.fn() }));
beforeEach(() => vi.resetAllMocks());

describe("citation navigation lifecycle", () => {
  it("consumes the handoff once under StrictMode without losing the target", async () => {
    const target = { page: 57, quote: "The source passage", bbox: [1, 2, 3, 4] };
    vi.mocked(takeReaderTarget).mockReturnValueOnce(target).mockReturnValue(null);
    const { result } = renderHook(useReaderHandoff, { wrapper: StrictMode });
    await waitFor(() => expect(result.current).toEqual(target));
    expect(takeReaderTarget).toHaveBeenCalledTimes(1);
  });

  it("does not consume a target for a mount abandoned before its callback", async () => {
    const hook = renderHook(useReaderHandoff);
    hook.unmount();
    await act(async () => {});
    expect(takeReaderTarget).not.toHaveBeenCalled();
  });

  it("applies changed citation requests while preserving later manual jumps", () => {
    const bbox = [118, 595, 879, 897];
    const { result, rerender } = renderHook(useCitationDocumentJump, {
      initialProps: { unit: "57", quote: "Source passage", bbox, bboxSpace: "normalised" as const },
    });
    expect(result.current[0]).toMatchObject({ locator: 57, nonce: 1, bbox, bboxSpace: "normalised" });
    act(() => result.current[1]({ locator: 60, nonce: 2 }));
    rerender({ unit: "57", quote: "Source passage", bbox, bboxSpace: "normalised" });
    expect(result.current[0]).toEqual({ locator: 60, nonce: 2 });
    rerender({ unit: "70", quote: "Other passage", bbox, bboxSpace: "normalised" });
    expect(result.current[0]).toMatchObject({ locator: 70, quote: "Other passage", nonce: 3 });
    rerender({ unit: "", quote: "", bbox, bboxSpace: "normalised" });
    expect(result.current[0]).toMatchObject({ locator: 70, nonce: 3 });
  });
});
