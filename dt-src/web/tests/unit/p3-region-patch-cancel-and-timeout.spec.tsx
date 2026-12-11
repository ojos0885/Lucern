import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";

const testMocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
}));

vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => "ws-p3-test",
  scopedUrl: (url: string) => url,
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => (
    <span data-testid="mock-inline-math">{text}</span>
  ),
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => testMocks.apiRequest(...args),
}));

import { ApiError, isApiError } from "@/shared/api/errors";
import {
  DEFAULT_REGION_REFINE_TIMEOUT_MS,
  refinePageRegionPatch,
} from "@/features/reading-patches/transport/region-patches-client";
import {
  clearPdfRegionPatchCache,
  PdfRegionPatchOverlay,
} from "@/features/reading-patches/components/PdfRegionPatchOverlay";

function makePatch(overrides: Record<string, unknown> = {}) {
  return {
    patch_id: "patch_p3_1",
    material_id: "mat_p3",
    source_sha256: "sha_p3",
    locator: 1,
    region_kind: "formula" as const,
    bbox: [0.1, 0.2, 0.5, 0.3] as [number, number, number, number],
    anchor_block_hashes: ["h1"],
    original_excerpt: "garbled",
    repaired_markdown: "",
    anomaly_score_before: 0.7,
    anomaly_score_after: 0,
    ocr_bucket: "formula_review",
    ocr_bucket_prob: 0.9,
    status: "detected" as const,
    model_used: "",
    applied_revision: 0,
    created_at: 1,
    updated_at: 1,
    ...overrides,
  };
}

function setupListAndHangingRefine(materialId: string) {
  const capturedSignals: AbortSignal[] = [];
  testMocks.apiRequest.mockImplementation(
    (_method: string, route: string, options?: { signal?: AbortSignal }) => {
      if (route.endsWith("/region-patches")) {
        return Promise.resolve({
          material_id: materialId,
          locator: 1,
          revision: 1,
          base_revision: 1,
          patches: [
            makePatch({
              material_id: materialId,
              patch_id: `patch_${materialId}`,
            }),
          ],
        });
      }
      if (route.endsWith("/refine")) {
        if (options?.signal) {
          capturedSignals.push(options.signal);
        }
        return new Promise((_resolve, reject) => {
          options?.signal?.addEventListener(
            "abort",
            () => {
              reject(new DOMException("Aborted", "AbortError"));
            },
            { once: true },
          );
        });
      }
      return Promise.resolve({});
    },
  );
  return capturedSignals;
}

beforeAll(async () => {
  initI18n("en");
  await ensureLanguage("en");
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

beforeEach(() => {
  vi.clearAllMocks();
  clearPdfRegionPatchCache();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("Track T4 — Region patch 30s timeout, stopwatch & manual/lifecycle cancel", () => {
  it("exports DEFAULT_REGION_REFINE_TIMEOUT_MS = 30_000 and distinguishes manual AbortError vs 408 timeout", async () => {
    expect(DEFAULT_REGION_REFINE_TIMEOUT_MS).toBe(30_000);

    // 1. Default timeoutMs is 30_000 and unified signal is passed
    testMocks.apiRequest.mockResolvedValueOnce({
      ok: true,
      cached: false,
      vision_required: false,
      patch: makePatch({ status: "pending_review", repaired_markdown: "$x$" }),
    });
    await refinePageRegionPatch("mat_client_1", 1, { patch_id: "p1" }, "ws_1");
    expect(testMocks.apiRequest).toHaveBeenCalledWith(
      "post",
      "/api/reading/materials/{material_id}/pages/{locator}/region-patches/refine",
      expect.objectContaining({
        timeoutMs: 30_000,
        signal: expect.any(AbortSignal),
      }),
    );

    // 2. Manual caller abort throws DOMException(name="AbortError")
    const callerController = new AbortController();
    let forwardedSignal: AbortSignal | undefined;
    testMocks.apiRequest.mockImplementationOnce(
      (_method: string, _route: string, opts?: { signal?: AbortSignal }) => {
        forwardedSignal = opts?.signal;
        return new Promise(() => {});
      },
    );
    const manualPromise = refinePageRegionPatch(
      "mat_client_2",
      1,
      { patch_id: "p2" },
      "ws_1",
      { signal: callerController.signal, timeoutMs: 30_000 },
    ).catch((e: unknown) => e);

    callerController.abort();
    const manualErr = await manualPromise;
    expect(forwardedSignal?.aborted).toBe(true);
    expect(manualErr).toBeInstanceOf(DOMException);
    expect((manualErr as DOMException).name).toBe("AbortError");
    expect(isApiError(manualErr)).toBe(false);

    // 3. Internal timeoutMs expiry throws ApiError(code="request_timeout", status=408)
    vi.useFakeTimers();
    const liveCaller = new AbortController();
    testMocks.apiRequest.mockImplementationOnce(() => new Promise(() => {}));
    const timeoutPromise = refinePageRegionPatch(
      "mat_client_3",
      1,
      { patch_id: "p3" },
      "ws_1",
      { signal: liveCaller.signal, timeoutMs: 30_000 },
    ).catch((e: unknown) => e);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_050);
    });
    const timeoutErr = await timeoutPromise;
    expect(isApiError(timeoutErr)).toBe(true);
    expect((timeoutErr as ApiError).code).toBe("request_timeout");
    expect((timeoutErr as ApiError).status).toBe(408);
    expect(liveCaller.signal.aborted).toBe(false);
  });

  it("renders live stopwatch + cancel button, and manual cancel resets UI with NO red error banner", async () => {
    vi.useFakeTimers();
    const capturedSignals = setupListAndHangingRefine("mat_cancel_ui");

    render(
      <PdfRegionPatchOverlay
        materialId="mat_cancel_ui"
        locator={1}
        workspaceId="ws-p3"
      />,
    );

    // Flush 180ms initial list debounce
    await act(async () => {
      await vi.advanceTimersByTimeAsync(220);
    });

    const box = screen.getByTestId("region-patch-box-patch_mat_cancel_ui");
    fireEvent.click(box);

    const refineBtn = screen.getByTestId("region-patch-refine-btn");
    fireEvent.click(refineBtn);

    expect(capturedSignals).toHaveLength(1);
    expect(capturedSignals[0].aborted).toBe(false);
    expect(screen.getByTestId("region-patch-cancel-refine-btn")).toBeInTheDocument();
    expect(screen.getByTestId("region-patch-refine-btn")).toBeDisabled();
    expect(screen.getByTestId("region-patch-refine-btn").textContent).toMatch(/0s/);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.getByTestId("region-patch-refine-btn").textContent).toMatch(/2s/);

    // Click explicit Cancel button -> aborts request, resets busyAction, and shows ZERO error banner
    await act(async () => {
      fireEvent.click(screen.getByTestId("region-patch-cancel-refine-btn"));
      await Promise.resolve();
    });

    expect(capturedSignals[0].aborted).toBe(true);
    expect(screen.queryByTestId("region-patch-cancel-refine-btn")).toBeNull();
    expect(screen.queryByTestId("region-patch-error")).toBeNull();
    expect(screen.getByTestId("region-patch-refine-btn")).not.toBeDisabled();
  });

  it("auto-aborts in-flight refinement on close button, Escape key, page change, and unmount", async () => {
    // 1) Close button
    const sigClose = setupListAndHangingRefine("mat_exit_close");
    const r1 = render(
      <PdfRegionPatchOverlay
        materialId="mat_exit_close"
        locator={1}
        workspaceId="ws-p3"
      />,
    );
    fireEvent.click(await screen.findByTestId("region-patch-box-patch_mat_exit_close"));
    fireEvent.click(await screen.findByTestId("region-patch-refine-btn"));
    await waitFor(() => expect(sigClose).toHaveLength(1));
    expect(sigClose[0].aborted).toBe(false);
    fireEvent.click(screen.getByTestId("region-patch-close-btn"));
    expect(sigClose[0].aborted).toBe(true);
    r1.unmount();

    // 2) Escape key
    const sigEsc = setupListAndHangingRefine("mat_exit_esc");
    const r2 = render(
      <PdfRegionPatchOverlay
        materialId="mat_exit_esc"
        locator={1}
        workspaceId="ws-p3"
      />,
    );
    fireEvent.click(await screen.findByTestId("region-patch-box-patch_mat_exit_esc"));
    fireEvent.click(await screen.findByTestId("region-patch-refine-btn"));
    await waitFor(() => expect(sigEsc).toHaveLength(1));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(sigEsc[0].aborted).toBe(true);
    r2.unmount();

    // 3) Locator / page change
    const sigPage = setupListAndHangingRefine("mat_exit_page");
    const r3 = render(
      <PdfRegionPatchOverlay
        materialId="mat_exit_page"
        locator={1}
        workspaceId="ws-p3"
      />,
    );
    fireEvent.click(await screen.findByTestId("region-patch-box-patch_mat_exit_page"));
    fireEvent.click(await screen.findByTestId("region-patch-refine-btn"));
    await waitFor(() => expect(sigPage).toHaveLength(1));
    r3.rerender(
      <PdfRegionPatchOverlay
        materialId="mat_exit_page"
        locator={2}
        workspaceId="ws-p3"
      />,
    );
    expect(sigPage[0].aborted).toBe(true);
    r3.unmount();

    // 4) Unmount
    const sigUnmount = setupListAndHangingRefine("mat_exit_unmount");
    const r4 = render(
      <PdfRegionPatchOverlay
        materialId="mat_exit_unmount"
        locator={1}
        workspaceId="ws-p3"
      />,
    );
    fireEvent.click(await screen.findByTestId("region-patch-box-patch_mat_exit_unmount"));
    fireEvent.click(await screen.findByTestId("region-patch-refine-btn"));
    await waitFor(() => expect(sigUnmount).toHaveLength(1));
    expect(sigUnmount[0].aborted).toBe(false);
    r4.unmount();
    expect(sigUnmount[0].aborted).toBe(true);
  });

  it("shows localized timeout error banner when 30s timeout expires", async () => {
    vi.useFakeTimers();
    setupListAndHangingRefine("mat_timeout_banner");

    render(
      <PdfRegionPatchOverlay
        materialId="mat_timeout_banner"
        locator={1}
        workspaceId="ws-p3"
      />,
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(220);
    });

    fireEvent.click(screen.getByTestId("region-patch-box-patch_mat_timeout_banner"));
    fireEvent.click(screen.getByTestId("region-patch-refine-btn"));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_100);
    });

    const errBanner = screen.getByTestId("region-patch-error");
    expect(errBanner.textContent).toMatch(/timed out|超时/i);
    expect(screen.getByTestId("region-patch-refine-btn")).not.toBeDisabled();
  });
});
