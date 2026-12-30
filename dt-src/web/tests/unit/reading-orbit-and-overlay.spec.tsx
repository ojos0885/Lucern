import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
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
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { OrbitMicroQuizBar } from "@/features/reading-orbit/components/OrbitMicroQuizBar";
import { PdfPage } from "@/components/reading/PdfPage";
import { pdfCanvasBudget } from "@/lib/pdf-vram-manager";
import { outputScale, type PdfDocument } from "@/lib/pdfjs-loader";
import type {
  OrbitPromptResponse,
  OrbitSubmitResponse,
} from "@/features/reading-orbit/transport/orbit-client";

const apiMocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: apiMocks.apiRequest,
}));

vi.mock("@/lib/pdfjs-loader", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/pdfjs-loader")>();
  return {
    ...actual,
    loadPdfjs: async () => ({
      OPS: {
        save: 10,
        restore: 11,
        transform: 12,
        paintFormXObjectBegin: 13,
        paintFormXObjectEnd: 14,
        paintImageXObject: 85,
      },
      TextLayer: class {
        async render() {}
        cancel() {}
      },
    }),
  };
});

const FORBIDDEN_UI_TERMS_RE = /\b(?:univ_stem|check_[a-z_]+|KST|BKT|FSRS|L0|L1|L2)\b/;
const FORBIDDEN_SLASH_LEVELS_RE = /L0\/L1\/L2/;

let i18nInstance: ReturnType<typeof initI18n>;

function makePrompt(overrides: Partial<OrbitPromptResponse> = {}): OrbitPromptResponse {
  return {
    material_id: "mat_calc_1",
    locator: 1,
    has_prompt: true,
    needs_model_config: false,
    prompt_source: "atlas_bank",
    prompt_key: "orbit:mat_calc_1:1:atlas_bank:abc123",
    kc_id: "u_calc.limit_def",
    kc_name_zh: "极限定义",
    question: "计算极限 $\\lim_{x \\to 0} \\frac{\\sin x}{x}$ 的值为多少？",
    expected_answer: "$1$",
    explanation: "利用夹逼定理可得 $\\lim_{x \\to 0} \\frac{\\sin x}{x} = 1$。",
    source_excerpt: "对于任意 $\\varepsilon > 0$，存在 $\\delta > 0$。",
    accepted_variants: ["1"],
    sympy_expr: "1",
    must_include_any: [],
    trap_patterns: [],
    material_kind: "general",
    fsrs_polluted: false,
    mutates_verified_mastered: false,
    ...overrides,
  };
}

function makeSubmitResponse(
  overrides: Partial<OrbitSubmitResponse> = {},
): OrbitSubmitResponse {
  return {
    attempt_id: "orb_1",
    material_id: "mat_calc_1",
    locator: 1,
    action: "answered",
    verdict: "correct",
    tier_hit: "tier1_sympy",
    feedback_zh: "回答正确！掌握了核心极限。",
    feedback_en: "Spot on! You got the key limit.",
    matched_misconception_code: null,
    fsrs_opted_in: false,
    staged_card_id: "",
    paper_guard_suppressed: false,
    paper_guard_reason: "",
    fsrs_polluted: false,
    mutates_verified_mastered: false,
    ...overrides,
  };
}

beforeAll(() => {
  i18nInstance = initI18n("zh");
  i18nInstance.addResourceBundle("en", "app", appEn, true, true);
  i18nInstance.addResourceBundle("zh", "app", appZh, true, true);
});

beforeEach(async () => {
  vi.clearAllMocks();
  await i18nInstance.changeLanguage("zh");
});

afterEach(() => {
  vi.restoreAllMocks();
  cleanup();
});

describe("OrbitMicroQuizBar", () => {
  it("renders collapsed warm-paper pill by default, hides when hidden=true, and aborts stale requests on page turn with allow_llm_generate=false", async () => {
    const signals: AbortSignal[] = [];
    apiMocks.apiRequest.mockImplementation(
      (_method: string, route: string, opts?: { signal?: AbortSignal; query?: Record<string, unknown> }) => {
        if (route.includes("orbit-prompt")) {
          if (opts?.signal) signals.push(opts.signal);
          const loc = (opts as { path?: { locator?: number } })?.path?.locator ?? 1;
          if (loc === 1) {
            // Keep page 1 in-flight until page 2 arrives
            return new Promise(() => {});
          }
          return Promise.resolve(makePrompt({ locator: loc }));
        }
        return Promise.resolve({});
      },
    );

    const { rerender, container } = render(
      <OrbitMicroQuizBar materialId="mat_calc_1" locator={1} workspaceId="ws_1" />,
    );

    // Collapsed by default, >=44px touch target
    const pill = screen.getByTestId("orbit-pill-trigger");
    expect(pill).toBeInTheDocument();
    expect(pill.className).toContain("min-h-[44px]");
    expect(screen.queryByTestId("orbit-quiz-card")).toBeNull();

    // First fetch must use allow_llm_generate: false
    expect(apiMocks.apiRequest).toHaveBeenCalledWith(
      "get",
      "/api/reading/materials/{material_id}/pages/{locator}/orbit-prompt",
      expect.objectContaining({
        path: { material_id: "mat_calc_1", locator: 1 },
        query: expect.objectContaining({ allow_llm_generate: false }),
        workspaceId: "ws_1",
      }),
    );

    // Page turn aborts stale request and fetches page 2 with allow_llm_generate: false
    rerender(<OrbitMicroQuizBar materialId="mat_calc_1" locator={2} workspaceId="ws_1" />);
    await waitFor(() => {
      expect(signals.length).toBeGreaterThanOrEqual(2);
    });
    expect(signals[0].aborted).toBe(true);
    expect(apiMocks.apiRequest).toHaveBeenLastCalledWith(
      "get",
      "/api/reading/materials/{material_id}/pages/{locator}/orbit-prompt",
      expect.objectContaining({
        path: { material_id: "mat_calc_1", locator: 2 },
        query: expect.objectContaining({ allow_llm_generate: false }),
      }),
    );

    await waitFor(() => {
      expect(pill).toHaveTextContent(appZh["v1_1_orbit.pillHasPrompt"]);
    });

    // Zen mode hidden=true renders nothing
    rerender(
      <OrbitMicroQuizBar materialId="mat_calc_1" locator={2} workspaceId="ws_1" hidden />,
    );
    expect(screen.queryByTestId("orbit-micro-quiz-bar")).toBeNull();
    expect(container.textContent).not.toMatch(FORBIDDEN_UI_TERMS_RE);
  });

  it("expands with InlineMathText (no raw '$'), supports Submit / Show Reference / Skip, exposes explicit Review Pool opt-in only after answering, and forbids FSRS/L0-L2 strings", async () => {
    apiMocks.apiRequest.mockImplementation(
      (
        _method: string,
        route: string,
        opts?: { body?: { action?: string; opt_in_fsrs?: boolean } },
      ) => {
        if (route.includes("orbit-prompt")) {
          return Promise.resolve(makePrompt());
        }
        if (route.includes("orbit-submit")) {
          if (opts?.body?.action === "skipped") {
            return Promise.resolve(
              makeSubmitResponse({
                action: "skipped",
                verdict: "none",
                feedback_zh: "",
                feedback_en: "",
              }),
            );
          }
          if (opts?.body?.opt_in_fsrs) {
            return Promise.resolve(
              makeSubmitResponse({
                action: "answered",
                fsrs_opted_in: true,
                staged_card_id: "inbox_99",
              }),
            );
          }
          return Promise.resolve(makeSubmitResponse());
        }
        return Promise.resolve({});
      },
    );

    const { container } = render(
      <OrbitMicroQuizBar materialId="mat_calc_1" locator={1} />,
    );

    const pill = await screen.findByTestId("orbit-pill-trigger");
    await waitFor(() => {
      expect(pill).toHaveTextContent(appZh["v1_1_orbit.pillHasPrompt"]);
    });

    // Expand card
    fireEvent.click(pill);
    await act(async () => { await vi.dynamicImportSettled(); });
    expect(screen.getByTestId("orbit-pill-trigger")).toBe(pill);
    const card = await screen.findByTestId("orbit-quiz-card");
    expect(card).toBeInTheDocument();

    // KaTeX rendered, no raw '$'
    const qEl = screen.getByTestId("orbit-question-text");
    expect(qEl.querySelectorAll(".katex").length).toBeGreaterThan(0);
    expect(qEl.textContent).not.toContain("$\\lim");

    // Reference answer collapsed by default; opt-in button NOT visible before answering
    expect(screen.queryByTestId("orbit-reference-panel")).toBeNull();
    expect(screen.queryByTestId("orbit-opt-in-btn")).toBeNull();

    // Show Reference toggles reference panel
    fireEvent.click(screen.getByTestId("orbit-toggle-answer-btn"));
    expect(await screen.findByTestId("orbit-reference-panel")).toBeInTheDocument();
    expect(container.textContent).not.toContain("$\\varepsilon");

    // Skip sends action="skipped" and does NOT show Review Pool button
    fireEvent.click(screen.getByTestId("orbit-skip-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("orbit-feedback")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("orbit-opt-in-btn")).toBeNull();

    // Answer & Submit -> reveals Review Pool opt-in button
    fireEvent.change(screen.getByTestId("orbit-answer-input"), {
      target: { value: "1" },
    });
    fireEvent.click(screen.getByTestId("orbit-submit-btn"));

    const optInBtn = await screen.findByTestId("orbit-opt-in-btn");
    expect(optInBtn).toHaveTextContent(appZh["v1_1_orbit.addToReviewPoolBtn"]);

    // Clicking opt-in sends opt_in_fsrs: true and marks added
    fireEvent.click(screen.getByTestId("orbit-opt-in-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("orbit-opted-in-badge")).toBeInTheDocument();
    });
    expect(apiMocks.apiRequest).toHaveBeenLastCalledWith(
      "post",
      "/api/reading/materials/{material_id}/pages/{locator}/orbit-submit",
      expect.objectContaining({
        body: expect.objectContaining({
          action: "answered",
          opt_in_fsrs: true,
        }),
      }),
    );

    // Zero forbidden internal pedagogy strings anywhere in rendered DOM
    expect(container.textContent).not.toMatch(FORBIDDEN_UI_TERMS_RE);
    expect(container.textContent).not.toMatch(FORBIDDEN_SLASH_LEVELS_RE);

    // Verify EN locale label ("Add to Review Pool") when rendered in EN
    cleanup();
    await act(async () => {
      await i18nInstance.changeLanguage("en");
    });
    render(<OrbitMicroQuizBar materialId="mat_calc_1" locator={1} />);
    const enPill = await screen.findByTestId("orbit-pill-trigger");
    await waitFor(() => {
      expect(enPill).toHaveTextContent(appEn["v1_1_orbit.pillHasPrompt"]);
    });
    fireEvent.click(enPill);
    fireEvent.change(await screen.findByTestId("orbit-answer-input"), {
      target: { value: "1" },
    });
    fireEvent.click(screen.getByTestId("orbit-submit-btn"));
    expect(await screen.findByTestId("orbit-opt-in-btn")).toHaveTextContent(
      "Add to Review Pool",
    );
  });

  it("displays needs_model_config notice when backend reports no configured model", async () => {
    apiMocks.apiRequest.mockImplementation(
      (
        _method: string,
        _route: string,
        opts?: { query?: { allow_llm_generate?: boolean } },
      ) => {
        if (opts?.query?.allow_llm_generate) {
          return Promise.resolve(
            makePrompt({
              has_prompt: false,
              needs_model_config: true,
              prompt_source: null,
              prompt_key: "",
              question: "",
              expected_answer: "",
            }),
          );
        }
        return Promise.resolve(
          makePrompt({
            has_prompt: false,
            needs_model_config: false,
            prompt_source: null,
            prompt_key: "",
            question: "",
            expected_answer: "",
          }),
        );
      },
    );

    render(<OrbitMicroQuizBar materialId="mat_calc_1" locator={3} />);
    await waitFor(() => {
      expect(apiMocks.apiRequest).toHaveBeenCalledTimes(1);
    });

    fireEvent.click(screen.getByTestId("orbit-pill-trigger"));
    expect(await screen.findByTestId("orbit-needs-model-config")).toBeInTheDocument();
  });
});

describe("P2-T4 PDF reader black-screen & lag regressions", () => {
  it("removes viewTransitionName, PdfBilingualOverlayLayer, and contentVisibility from ReaderPane and PdfDocumentView", () => {
    const here = path.dirname(fileURLToPath(import.meta.url));
    const readerPaneSrc = fs.readFileSync(
      path.resolve(here, "../../components/reading/ReaderPane.tsx"),
      "utf8",
    );
    const pdfDocViewSrc = fs.readFileSync(
      path.resolve(here, "../../components/reading/PdfDocumentView.tsx"),
      "utf8",
    );

    expect(readerPaneSrc).not.toContain("viewTransitionName");
    expect(readerPaneSrc).not.toContain("dt-citation-open");
    expect(readerPaneSrc).not.toContain("PdfBilingualOverlayLayer");
    expect(readerPaneSrc).not.toContain("renderPageOverlay");
    expect(readerPaneSrc).not.toContain("reader-bilingual-mode-bar");

    expect(pdfDocViewSrc).not.toContain("contentVisibility");
    expect(pdfDocViewSrc).not.toContain("containIntrinsicSize");
    expect(pdfDocViewSrc).not.toContain("renderPageOverlay");
    expect(pdfDocViewSrc).not.toContain("renderBilingualOverlay");
  });

  it("caps Electron renderer PDF canvas VRAM budget at 96 MiB and DPR outputScale at 1.5", () => {
    expect(pdfCanvasBudget({ userAgent: "Mozilla/5.0 Electron/33.0.0 Chrome/130.0.0.0" })).toBe(
      96 * 1024 * 1024,
    );
    expect(
      pdfCanvasBudget({
        deviceMemory: 4,
        userAgent: "Mozilla/5.0 Electron/33.0.0 Chrome/130.0.0.0",
      }),
    ).toBe(64 * 1024 * 1024);

    const origDpr = window.devicePixelRatio;
    const origUa = navigator.userAgent;
    Object.defineProperty(window, "devicePixelRatio", { configurable: true, value: 2.5 });
    Object.defineProperty(navigator, "userAgent", {
      configurable: true,
      value: "Mozilla/5.0 Electron/33.0.0 Chrome/130.0.0.0",
    });
    try {
      expect(outputScale()).toBe(1.5);
    } finally {
      Object.defineProperty(window, "devicePixelRatio", { configurable: true, value: origDpr });
      Object.defineProperty(navigator, "userAgent", { configurable: true, value: origUa });
    }
  });

  it("skips pageImageBoxes operator-list decoding when priority > 0 or movingFast and recovers active canvas backing store loss", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D);

    let renderCalls = 0;
    const getOperatorList = vi.fn(async () => ({
      fnArray: [12, 85],
      argsArray: [[100, 0, 0, 50, 20, 30], ["img"]],
    }));
    const doc = {
      getPage: async () => ({
        getViewport: ({ scale }: { scale: number }) => ({
          width: 600 * scale,
          height: 800 * scale,
          transform: [scale, 0, 0, -scale, 0, 800 * scale],
        }),
        render: () => {
          renderCalls += 1;
          return { promise: Promise.resolve(), cancel: () => undefined };
        },
        getTextContent: async () => ({ items: [] }),
        getOperatorList,
        cleanup: () => undefined,
      }),
    } as unknown as PdfDocument;

    const view = render(
      <PdfPage
        doc={doc}
        locator={1}
        width={500}
        fallbackRatio={800 / 600}
        active
        priority={1}
        movingFast={false}
        annotations={[]}
        inkKey="t4-priority-gate:1"
      />,
    );

    const canvas = () => view.container.querySelector("canvas")!;
    await waitFor(() => expect(canvas().dataset.readerPdfPainted).toBe("true"));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });
    expect(getOperatorList).not.toHaveBeenCalled();

    // Still skipped when priority === 0 while movingFast is true.
    view.rerender(
      <PdfPage
        doc={doc}
        locator={1}
        width={500}
        fallbackRatio={800 / 600}
        active
        priority={0}
        movingFast
        annotations={[]}
        inkKey="t4-priority-gate:1"
      />,
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });
    expect(getOperatorList).not.toHaveBeenCalled();

    // Once settled primary page (priority === 0 && !movingFast), picture hotspots decode once.
    view.rerender(
      <PdfPage
        doc={doc}
        locator={1}
        width={500}
        fallbackRatio={800 / 600}
        active
        priority={0}
        movingFast={false}
        annotations={[]}
        inkKey="t4-priority-gate:1"
      />,
    );
    await waitFor(() => expect(getOperatorList).toHaveBeenCalledTimes(1));

    // Visibility recovery triggers repaint ONLY when active primary painted canvas lost backing store.
    const callsBeforeRecovery = renderCalls;
    canvas().width = 0;
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await waitFor(() => expect(renderCalls).toBe(callsBeforeRecovery + 1));
  });
});
