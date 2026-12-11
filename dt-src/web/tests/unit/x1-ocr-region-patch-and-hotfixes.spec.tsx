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
  getLocalOcrJob: vi.fn(),
  runPageFormulaHeal: vi.fn(),
  runPageVisionOcr: vi.fn(),
  runBatchVisionOcr: vi.fn(),
  startLocalOcrJob: vi.fn(),
  cancelLocalOcrJob: vi.fn(),
  listPageRegionPatches: vi.fn(),
  refinePageRegionPatch: vi.fn(),
  decidePageRegionPatch: vi.fn(),
  revealWorkedExample: vi.fn(),
  getGuidancePolicy: vi.fn(),
  fetchOfflineKcPack: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => "ws-x1-test",
  scopedUrl: (url: string) => url,
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => testMocks.notify(...args),
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => (
    <span data-testid="mock-inline-math">{text}</span>
  ),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => testMocks.apiRequest(...args),
}));

vi.mock("@/lib/reading-vision-ocr-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/reading-vision-ocr-api")>();
  return {
    ...actual,
    getLocalOcrJob: (...args: unknown[]) => testMocks.getLocalOcrJob(...args),
    runPageFormulaHeal: (...args: unknown[]) => testMocks.runPageFormulaHeal(...args),
    runPageVisionOcr: (...args: unknown[]) => testMocks.runPageVisionOcr(...args),
    runBatchVisionOcr: (...args: unknown[]) => testMocks.runBatchVisionOcr(...args),
    startLocalOcrJob: (...args: unknown[]) => testMocks.startLocalOcrJob(...args),
    cancelLocalOcrJob: (...args: unknown[]) => testMocks.cancelLocalOcrJob(...args),
  };
});

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (orig) => {
  const actual = await orig<typeof import("@/features/pedagogy/transport/guidance-policy-api")>();
  return {
    ...actual,
    getGuidancePolicy: (...args: unknown[]) => testMocks.getGuidancePolicy(...args),
    revealWorkedExample: (...args: unknown[]) => testMocks.revealWorkedExample(...args),
  };
});

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchOfflineKcPack: (...args: unknown[]) => testMocks.fetchOfflineKcPack(...args),
  };
});

import { requestBlob, requestJson } from "@/shared/api/client";
import { ApiError, isApiError } from "@/shared/api/errors";
import { refinePageRegionPatch } from "@/features/reading-patches/transport/region-patches-client";
import { PdfRegionPatchOverlay } from "@/features/reading-patches/components/PdfRegionPatchOverlay";
import {
  clearReadingOcrCapabilitiesCache,
  getReadingOcrCapabilities,
} from "@/features/reading-ocr/transport/offline-ocr-client";
import { PdfVisionOcrBanner } from "@/components/reading/PdfVisionOcrBanner";
import { PdfSnipActions } from "@/components/reading/PdfSnipActions";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { Calc300Arena } from "@/features/calc-drill/components/Calc300Arena";
import type { StepScaffoldSessionResponse } from "@/lib/learning-api";

function makePatch(overrides: Record<string, unknown> = {}) {
  return {
    patch_id: "patch_1",
    material_id: "mat_x1",
    source_sha256: "sha",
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

function makeStepSession(): StepScaffoldSessionResponse {
  return {
    session_id: "step_a2_1",
    path_id: "path_a2",
    problem_id: "prob_a2",
    atlas_kc_id: "u_calc.u01.t01.s1",
    subject_id: "u_calc",
    unit_id: "u01",
    kc_name_zh: "极限运算",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "unseen",
    stem_zh: "求极限 $\\lim_{x\\to 0} x$",
    stem_en: "",
    angle: "standard",
    unseen: false,
    explicit_worked_example_mode: false,
    can_use_hints: true,
    cbm_required: false,
    current_step_index: 0,
    total_steps: 1,
    completed_step_ids: [],
    hint_levels_used: {},
    steps: [
      {
        step_id: "s1",
        step_index: 1,
        kc_id: "u_calc.u01.t01.s1",
        prompt_zh: "填写结果",
        prompt_en: "",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
        completed: false,
        hint_level_used: 0,
        max_hints: 2,
        action_zh: "",
        why_zh: "",
        worked_answer: null,
      },
    ],
    concept_rubric: [],
    completed: false,
    independent_pass: false,
    visualizer_engine: "none",
    visualizer_template_id: "",
  };
}

function mockJsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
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
  clearReadingOcrCapabilitiesCache();
  testMocks.getGuidancePolicy.mockResolvedValue({
    strict_lock_enabled: false,
    practice_default_mode: "standard",
  });
  testMocks.fetchOfflineKcPack.mockResolvedValue(null);
  testMocks.getLocalOcrJob.mockResolvedValue({
    material_id: "mat_x1",
    status: "idle",
    local_ocr_available: false,
    vision_model_available: false,
    vision_model_source: "none",
    vision_model_name: "",
    total: 0,
    processed: 0,
    succeeded: 0,
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.useRealTimers();
});

describe("Batch X1 Track T3 — Hotfix B2, Zero-API OCR UI, Hotfix A2 & Calc300 Badge", () => {
  it("B2.1: client.ts maps TimeoutError and timeout AbortError to request_timeout (408) instead of network_error", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    // 1. Direct DOMException TimeoutError
    fetchMock.mockRejectedValueOnce(new DOMException("The operation timed out", "TimeoutError"));
    let caught: unknown;
    try {
      await requestJson("/api/test/timeout");
    } catch (err) {
      caught = err;
    }
    expect(isApiError(caught)).toBe(true);
    expect((caught as ApiError).code).toBe("request_timeout");
    expect((caught as ApiError).status).toBe(408);
    expect((caught as ApiError).message).toBe("Request timed out");

    // 2. Internal timeoutMs firing -> AbortError converted to request_timeout
    vi.useFakeTimers();
    fetchMock.mockImplementationOnce(
      (_url: string, init?: RequestInit) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("The operation was aborted", "AbortError"));
          });
        }),
    );
    const pending = requestBlob("/api/test/slow-blob", { timeoutMs: 25 }).catch((e) => e);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30);
    });
    const blobErr = await pending;
    expect(isApiError(blobErr)).toBe(true);
    expect((blobErr as ApiError).code).toBe("request_timeout");
    expect((blobErr as ApiError).status).toBe(408);
    vi.useRealTimers();

    // 3. Real network failure still maps to network_error
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const netErr = await requestJson("/api/test/offline").catch((e) => e);
    expect(isApiError(netErr)).toBe(true);
    expect((netErr as ApiError).code).toBe("network_error");
  });

  it("B2.2: refinePageRegionPatch sends timeoutMs: 30_000 and PdfRegionPatchOverlay shows localized timeout/network errors", async () => {
    testMocks.apiRequest.mockResolvedValueOnce({
      ok: true,
      cached: false,
      vision_required: false,
      patch: makePatch({ status: "pending_review", repaired_markdown: "$x^2$" }),
    });
    await refinePageRegionPatch("mat_x1", 1, { patch_id: "patch_1" }, "ws_1");
    expect(testMocks.apiRequest).toHaveBeenCalledWith(
      "post",
      "/api/reading/materials/{material_id}/pages/{locator}/region-patches/refine",
      expect.objectContaining({ timeoutMs: 30_000 }),
    );

    // Mount overlay with 1 detected patch
    testMocks.apiRequest.mockImplementation((_method: string, route: string) => {
      if (route.endsWith("/region-patches")) {
        return Promise.resolve({
          material_id: "mat_b2",
          locator: 1,
          revision: 1,
          base_revision: 1,
          patches: [makePatch({ material_id: "mat_b2", patch_id: "p_timeout" })],
        });
      }
      if (route.endsWith("/refine")) {
        return Promise.reject(
          new ApiError({
            code: "request_timeout",
            message: "Request timed out",
            retryable: true,
            scope: "network",
            status: 408,
          }),
        );
      }
      return Promise.resolve({});
    });

    render(<PdfRegionPatchOverlay materialId="mat_b2" locator={1} workspaceId="ws-b2" />);

    const box = await screen.findByTestId("region-patch-box-p_timeout");
    fireEvent.click(box);

    const refineBtn = await screen.findByTestId("region-patch-refine-btn");
    fireEvent.click(refineBtn);

    const errBanner = await screen.findByTestId("region-patch-error");
    expect(errBanner.textContent).toMatch(/timed out|超时/i);
    expect(errBanner.textContent).not.toContain("Unable to reach the server");
    await waitFor(() => {
      expect(screen.getByTestId("region-patch-refine-btn")).not.toBeDisabled();
    });

    // Structured !res.ok with reason: "provider_error"
    testMocks.apiRequest.mockImplementationOnce(() =>
      Promise.resolve({
        ok: false,
        cached: false,
        vision_required: false,
        reason: "provider_error",
        message: "upstream 503",
        patch: null,
      }),
    );
    fireEvent.click(screen.getByTestId("region-patch-refine-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("region-patch-error").textContent).toMatch(
        /temporarily unavailable|识别服务暂不可用/i,
      );
    });
  });

  it("Reader OCR: getReadingOcrCapabilities caches per session and PdfVisionOcrBanner unlocks offline without VLM key", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({
          local_formula_ocr_available: true,
          umi_ocr_available: false,
          umi_ocr_url: "http://127.0.0.1:1224",
          vlm_available: false,
          active_pack_id: "ocr-umi-rapid-v1",
          recommended_engine: "formula",
        }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const caps1 = await getReadingOcrCapabilities();
    const caps2 = await getReadingOcrCapabilities();
    expect(caps1.local_formula_ocr_available).toBe(true);
    expect(caps2.local_formula_ocr_available).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    render(
      <PdfVisionOcrBanner
        materialId="mat_offline_1"
        locator={2}
        unitCount={15}
        flaggedPages={[2]}
        onEnableSnip={vi.fn()}
        onConnectModel={vi.fn()}
      />,
    );

    const readyBadge = await screen.findByTestId("pdf-vision-ocr-offline-ready");
    expect(readyBadge).toBeInTheDocument();
    expect(screen.queryByTestId("pdf-vision-ocr-configure-btn")).toBeNull();
  });

  it("Reader OCR: PdfSnipActions extracts via zero-API endpoint, switches modes, renders KaTeX & saves to Wiki", async () => {
    const clipboardWrite = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: clipboardWrite },
      configurable: true,
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/reading/ocr/capabilities")) {
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({
              local_formula_ocr_available: true,
              umi_ocr_available: true,
              umi_ocr_url: "http://127.0.0.1:1224",
              vlm_available: false,
              recommended_engine: "formula",
            }),
        };
      }
      if (url.includes("/api/reading/ocr/extract")) {
        const body = JSON.parse(String(init?.body || "{}"));
        if (body.save_to_wiki) {
          return {
            ok: true,
            status: 200,
            text: async () =>
              JSON.stringify({
                ok: true,
                markdown: "$$\\sum_{i=1}^n i$$",
                latex: "\\sum_{i=1}^n i",
                engine: "rapid_latex_onnx",
                elapsed_ms: 19,
                ingest_id: "wi_snip_001",
                mutates_verified_mastered: false,
                mutates_fsrs: false,
                reason: "",
              }),
          };
        }
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({
              ok: true,
              markdown: body.mode === "text" ? "Umi text block" : "$$\\sum_{i=1}^n i$$",
              latex: body.mode === "text" ? "" : "\\sum_{i=1}^n i",
              engine: body.mode === "text" ? "umi_ocr" : "rapid_latex_onnx",
              elapsed_ms: 21,
              ingest_id: null,
              reason: "",
            }),
        };
      }
      return { ok: true, status: 200, text: async () => "{}" };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <PdfSnipActions
        materialId="mat_snip_ocr"
        materialTitle="Linear Algebra"
        onDismiss={vi.fn()}
        initialCapture={{
          locator: 4,
          dataUrl: "data:image/png;base64,iVBORw0KGgo=",
          bbox: [100, 100, 500, 300],
          normRect: [0.1, 0.1, 0.5, 0.3],
          screenRect: { left: 100, top: 100, width: 220, height: 100 },
        }}
      />,
    );

    fireEvent.click(screen.getByTestId("snip-ocr-extract-btn"));
    expect(await screen.findByTestId("snip-ocr-result-dialog")).toBeInTheDocument();
    expect(screen.getByTestId("snip-ocr-katex-preview").textContent).toContain("\\sum_{i=1}^n i");

    // Copy LaTeX
    fireEvent.click(screen.getByTestId("snip-ocr-copy-latex"));
    await waitFor(() => {
      expect(clipboardWrite).toHaveBeenCalledWith("\\sum_{i=1}^n i");
    });

    // Switch mode to Umi-OCR (text)
    fireEvent.click(screen.getByTestId("snip-ocr-mode-umi-ocr"));
    await waitFor(() => {
      expect(screen.getByTestId("snip-ocr-engine-badge").textContent).toBe("umi_ocr");
    });

    // Save to Personal Wiki
    fireEvent.click(screen.getByTestId("snip-ocr-save-wiki"));
    expect(await screen.findByTestId("snip-ocr-wiki-saved")).toBeInTheDocument();
  });

  it("A2: StepScaffoldCard hides step-reveal-worked-example-btn once workedExample panel is revealed", async () => {
    testMocks.revealWorkedExample.mockResolvedValueOnce({
      session_id: "step_a2_1",
      worked_example_steps: [
        {
          step_index: 1,
          title_zh: "直接代入",
          body_zh: "因为 $x$ 连续，极限为 $0$。",
        },
      ],
      final_answer_zh: "0",
      remix_available: false,
      recommended_remix_seed: null,
    });

    render(<StepScaffoldCard pathId="path_a2" session={makeStepSession()} workspaceId="ws-a2" />);

    const revealBtn = await screen.findByTestId("step-reveal-worked-example-btn");
    fireEvent.click(revealBtn);

    expect(await screen.findByTestId("step-worked-example-panel")).toBeInTheDocument();
    expect(screen.queryByTestId("step-reveal-worked-example-btn")).toBeNull();
  });

  it("E3: Calc300Arena renders localized student-friendly badge and never leaks raw uc_* code (including unknown codes)", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/curriculum")) {
        return mockJsonResponse({
          track: "M1",
          total_levels: 1,
          completed_levels: 0,
          mastered_levels: 0,
          domains: [
            {
              domain_id: "D3",
              title_zh: "不定积分",
              title_en: "Indefinite Integrals",
              total_count: 1,
              completed_count: 0,
              levels: [
                {
                  level_no: 105,
                  code: "D3-105",
                  title_zh: "基础不定积分",
                  title_en: "Basic Integral",
                  generator_id: "indef_basic",
                  atlas_kc_id: "u_calc.u04.t01.s1",
                  difficulty: 1,
                  kaoyan_tracks: ["M1", "M2", "M3"],
                  status: "available",
                  best_accuracy_pct: null,
                  attempts_count: 0,
                  streak: 0,
                },
              ],
            },
          ],
        });
      }
      if (url.includes("/session")) {
        return mockJsonResponse({
          session_token: "tok_calc_105",
          level_no: 105,
          track: "M1",
          domain_id: "D3",
          generator_id: "indef_basic",
          atlas_kc_id: "u_calc.u04.t01.s1",
          items: [
            {
              item_index: 0,
              seed: 7,
              prompt_latex: "\\int x\\,dx",
              prompt_zh: "计算不定积分",
              hint_zh: "注意常数项",
              input_kind: "expr",
              expected_format_hint_zh: "表达式",
            },
          ],
        });
      }
      if (url.includes("/grade")) {
        const body = JSON.parse(String(init?.body || "{}"));
        const code =
          body.answer === "unknown"
            ? "uc_future_unmapped_code"
            : "uc_indef_const_c_missing";
        return mockJsonResponse({
          passed: false,
          level_no: 105,
          seed: 7,
          misconception_code: code,
          zero_spoiler_hint_zh: "再检查一下",
          expected_latex: "",
          feedback_zh: "还差一点",
          level_progress: {
            status: "available",
            attempts_count: 1,
            pass_count: 0,
            best_elapsed_sec: null,
            streak: 0,
          },
          mutates_learner_kc_state: false,
        });
      }
      return mockJsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<Calc300Arena initialLevel={105} initialTrack="M1" />);

    await screen.findByTestId("calc300-prompt");

    // Known uc_* code -> friendly localized label, attribute preserved
    fireEvent.change(screen.getByTestId("calc300-answer-input"), {
      target: { value: "x^2/2" },
    });
    fireEvent.click(screen.getByTestId("calc300-submit-btn"));

    const badge1 = await screen.findByTestId("calc300-misconception-code");
    expect(badge1).toHaveAttribute(
      "data-misconception-code",
      "uc_indef_const_c_missing",
    );
    expect(badge1.textContent).toBe("Missing constant +C");
    expect(badge1.textContent).not.toMatch(/\buc_/);

    // Unknown uc_* code -> fallback calcDrill.commonPitfallBadge, zero raw uc_* exposed
    fireEvent.change(screen.getByTestId("calc300-answer-input"), {
      target: { value: "unknown" },
    });
    fireEvent.click(screen.getByTestId("calc300-submit-btn"));

    await waitFor(() => {
      const badge2 = screen.getByTestId("calc300-misconception-code");
      expect(badge2).toHaveAttribute(
        "data-misconception-code",
        "uc_future_unmapped_code",
      );
      expect(badge2.textContent).toBe("Common pitfall");
      expect(badge2.textContent).not.toMatch(/\buc_/);
    });
  });
});
