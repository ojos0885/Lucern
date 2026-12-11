import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { SandboxedKitFrame } from "@/shared/ui/SandboxedKitFrame";
import {
  buildSandboxedKitSrcDoc,
  generateKitNonce,
  isTierSGeometryOrSpatial,
  KIT_MAX_HTML_BYTES,
} from "@/lib/viz-kit";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import { DiagramSvgFrame } from "@/components/learning/practice/DiagramSvgFrame";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import type {
  MasteryTopic,
  StepScaffoldSessionResponse,
} from "@/lib/learning-api";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";

const mocks = vi.hoisted(() => ({
  topic: null as MasteryTopic | null,
  startStepScaffoldSession: vi.fn(),
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn(),
  fetchCoreMemoryCard: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    startStepScaffoldSession: (...args: unknown[]) =>
      mocks.startStepScaffoldSession(...args),
    fetchMasteryAskHint: vi.fn().mockResolvedValue(""),
    fetchWeeklyPacingPlan: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/features/whiteboard/transport/whiteboard-api", async (orig) => {
  const actual =
    await orig<typeof import("@/features/whiteboard/transport/whiteboard-api")>();
  return {
    ...actual,
    fetchWhiteboardLessonDeck: mocks.fetchWhiteboardLessonDeck,
    listWhiteboardHighlights: mocks.listWhiteboardHighlights,
    fetchCoreMemoryCard: mocks.fetchCoreMemoryCard,
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      selectedBranches: {},
      isStreaming: false,
      sessionId: "sess_g1_1",
      workspaceId: "ws-g1",
      activeCapability: "",
      language: "zh",
      knowledgeBases: [],
    },
    sendMessage: vi.fn(),
    submitUserReply: vi.fn(),
    regenerateLastMessage: vi.fn(),
    resendLastMessage: vi.fn(),
    deleteTurn: vi.fn(),
    discardFailedSubmission: vi.fn(),
    retryFailedSubmission: vi.fn(),
    editMessage: vi.fn(),
    switchBranch: vi.fn(),
    loadMessageTrace: vi.fn(),
    releaseMessageTrace: vi.fn(),
    setMasterySessionMode: vi.fn(),
  }),
}));

vi.mock("@/hooks/useMasteryStudySession", () => ({
  useMasteryStudySession: () => ({
    topic: mocks.topic,
    topicError: null,
    knowledgeBases: [],
    sessionError: null,
    sessionLoading: false,
    sessionMode: "study" as const,
    refreshTopic: vi.fn(),
  }),
}));

vi.mock("@/hooks/useResearchOutlineContinuation", () => ({
  useResearchOutlineContinuation: () => vi.fn(),
}));

vi.mock("@/hooks/useMasteryOpening", () => ({
  useMasteryOpening: () => undefined,
}));

vi.mock("@/components/chat/home/LazySessionViewerPanel", () => ({
  default: () => <div data-testid="mock-session-viewer" />,
}));

vi.mock("@/components/chat/home/ChatViewerBridges", () => ({
  ChatViewerBridges: () => null,
}));

vi.mock("@/components/voice/SelectionSpeechToolbar", () => ({
  SelectionSpeechToolbar: () => null,
}));

vi.mock("@/components/space/learning/MasteryComposer", () => ({
  MasteryComposer: () => <div data-testid="mock-mastery-composer" />,
}));

function makeStepSession(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "sess_g1_tier_s",
    path_id: "path_h_math",
    problem_id: "prob_g1_1",
    atlas_kc_id: "h_math.u07.t02.s2",
    subject_id: "h_math",
    unit_id: "u07",
    kc_name_zh: "台体体积公式",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "practiced_assisted",
    stem_zh: "已知正四棱台上下底面积，求体积 $V$。",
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
        kc_id: "h_math.u07.t02.s2",
        prompt_zh: "写出体积",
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
    visualizer_engine: "html_kit_v2",
    visualizer_template_id: "math_geom_frustum",
    visualizer_html:
      "<!doctype html><html><head><title>棱台截面积演示</title></head><body><div>Kit</div></body></html>",
    diagram_svg: "",
    ...overrides,
  };
}

function extractNonceFromSrcDoc(srcdoc: string | null): string {
  const m = (srcdoc || "").match(
    /<meta\s+name=["']lucern-kit-nonce["']\s+content=["']([0-9a-f]{32})["']/i,
  );
  return m?.[1] ?? "";
}

function setViewportWidth(width: number) {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: width,
  });
}

beforeAll(() => {
  const i18n = initI18n("zh");
  i18n.addResourceBundle("en", "app", appEn, true, true);
  i18n.addResourceBundle("zh", "app", appZh, true, true);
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
  setViewportWidth(1280);
  mocks.topic = null;
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Lucern v1.1 Batch G1 Frontend Security & Hardening", () => {
  it("1) generateKitNonce uses 128-bit crypto.getRandomValues and buildSandboxedKitSrcDoc injects single nonce meta + offline CSP", () => {
    const spy = vi.spyOn(globalThis.crypto, "getRandomValues");
    const n1 = generateKitNonce();
    const n2 = generateKitNonce();
    expect(spy).toHaveBeenCalledTimes(2);
    expect(n1).toMatch(/^[0-9a-f]{32}$/);
    expect(n2).toMatch(/^[0-9a-f]{32}$/);
    expect(n1).not.toBe(n2);

    const rawWithFakeNonce =
      '<!doctype html><html><head><meta name="lucern-kit-nonce" content="spoofed"><title>T</title></head><body><div id="a">1</div></body></html>';
    const srcDoc = buildSandboxedKitSrcDoc(rawWithFakeNonce, n1, {
      initialTheme: "dark",
      kitId: "k1",
    });
    expect(srcDoc).toContain(`<meta name="lucern-kit-nonce" content="${n1}">`);
    expect(srcDoc).not.toContain('content="spoofed"');
    expect(srcDoc.match(/lucern-kit-nonce/g)?.length).toBe(1);
    expect(srcDoc).toContain("data-lucern-csp");
    expect(srcDoc).toContain('data-theme="dark"');
    expect(srcDoc).toContain('data-kit-id="k1"');
  });

  it("2) SandboxedKitFrame enforces sandbox='allow-scripts', strict AND source+nonce validation, 2400px cap, and <=64 KiB fail-closed guard", async () => {
    const html =
      "<!doctype html><html><head><title>Sandbox</title></head><body><div>OK</div></body></html>";
    const { rerender } = render(
      <SandboxedKitFrame html={html} title="Test Kit" testId="kit-test" />,
    );

    const iframe = screen.getByTestId("kit-test") as HTMLIFrameElement;
    expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
    expect(iframe.getAttribute("sandbox")).not.toContain("allow-same-origin");

    const nonce = extractNonceFromSrcDoc(iframe.getAttribute("srcdoc"));
    expect(nonce).toMatch(/^[0-9a-f]{32}$/);
    const win = iframe.contentWindow;
    expect(win).not.toBeNull();

    // Spoofed nonce with matching source -> REJECTED
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 900, nonce: "0".repeat(32) },
          source: win,
        }),
      );
    });
    expect(iframe.style.height).toBe("360px");

    // Missing nonce with matching source -> REJECTED
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 900 },
          source: win,
        }),
      );
    });
    expect(iframe.style.height).toBe("360px");

    // Matching nonce with wrong source -> REJECTED
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 900, nonce },
          source: window,
        }),
      );
    });
    expect(iframe.style.height).toBe("360px");

    // Unexpected origin with matching source + nonce -> REJECTED
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 900, nonce },
          source: win,
          origin: "https://evil.example",
        }),
      );
    });
    expect(iframe.style.height).toBe("360px");

    // Valid source && matching nonce -> ACCEPTED and capped at 2400px
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 1500, nonce },
          source: win,
        }),
      );
    });
    await waitFor(() => {
      expect(iframe.style.height).toBe("1508px");
    });

    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 4200, nonce },
          source: win,
        }),
      );
    });
    await waitFor(() => {
      expect(iframe.style.height).toBe("2400px");
    });

    // Empty HTML -> fail-closed fallback, no iframe rendered
    rerender(<SandboxedKitFrame html="   " title="Empty" testId="kit-test" />);
    expect(screen.queryByTestId("kit-test")).toBeNull();
    expect(screen.getByTestId("kit-test-fallback")).toHaveTextContent(
      appZh["v1_1_kit.emptyHtml"],
    );

    // > 64 KiB UTF-8 HTML (multi-byte CJK test: 22,000 chars * 3 bytes = 66,000 > 65,536 bytes) -> fail-closed
    const largeMultiByte = `<html><body>${"中".repeat(22000)}</body></html>`;
    expect(new TextEncoder().encode(largeMultiByte).length).toBeGreaterThan(
      KIT_MAX_HTML_BYTES,
    );
    rerender(
      <SandboxedKitFrame html={largeMultiByte} title="Too Large" testId="kit-test" />,
    );
    expect(screen.queryByTestId("kit-test")).toBeNull();
    expect(screen.getByTestId("kit-test-fallback")).toHaveTextContent(
      appZh["v1_1_kit.frameTooLarge"],
    );
  });

  it("3) StepScaffoldCard D5 auto-expands Tier S on desktop (>=1024px), stays collapsed on mobile (<768px) & non-Tier-S, caps at 2400px, and guards activeKcId mismatch", async () => {
    expect(
      isTierSGeometryOrSpatial({
        visualizer_template_id: "math_geom_frustum",
        atlas_kc_id: "h_math.u07.t02.s2",
      }),
    ).toBe(true);
    expect(
      isTierSGeometryOrSpatial({
        visualizer_template_id: "ucalc_eps_delta_v1",
        atlas_kc_id: "h_math.u01.t01.s1",
        subject_id: "h_math",
        unit_id: "u01",
      }),
    ).toBe(false);

    // Desktop >=1024px + Tier S -> auto-expanded
    setViewportWidth(1280);
    const tierSSession = makeStepSession();
    const { rerender, unmount } = render(
      <StepScaffoldCard
        pathId="path_h_math"
        session={tierSSession}
        activeKcId="h_math.u07.t02.s2"
      />,
    );
    const toggle = screen.getByTestId("step-scaffold-diagram-toggle");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const iframe = screen.getByTestId(
      "step-scaffold-visualizer-iframe",
    ) as HTMLIFrameElement;
    const nonce = extractNonceFromSrcDoc(iframe.getAttribute("srcdoc"));
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 2200, nonce },
          source: iframe.contentWindow,
        }),
      );
    });
    await waitFor(() => {
      expect(iframe.style.height).toBe("2208px");
    });

    // Switching to non-Tier-S session resets diagramOpen -> false
    rerender(
      <StepScaffoldCard
        pathId="path_h_math"
        session={makeStepSession({
          session_id: "sess_non_tier_s",
          atlas_kc_id: "h_math.u01.t01.s1",
          unit_id: "u01",
          visualizer_template_id: "ucalc_eps_delta_v1",
          visualizer_html:
            "<!doctype html><html><head><title>极限定义</title></head><body><div>Alg</div></body></html>",
        })}
        activeKcId="h_math.u01.t01.s1"
      />,
    );
    expect(screen.getByTestId("step-scaffold-diagram-toggle")).toHaveAttribute(
      "aria-expanded",
      "false",
    );

    // activeKcId mismatch guard
    rerender(
      <StepScaffoldCard
        pathId="path_h_math"
        session={tierSSession}
        activeKcId="h_math.u01.t01.s1"
      />,
    );
    const mismatchBanner = screen.getByTestId("step-scaffold-kc-mismatch");
    expect(mismatchBanner).toHaveTextContent(appZh["v1_1_kit.kcMismatchWarning"]);
    expect(screen.queryByTestId("step-scaffold-card")).toBeNull();
    unmount();

    // Mobile <768px + Tier S -> collapsed
    setViewportWidth(390);
    render(
      <StepScaffoldCard
        pathId="path_h_math"
        session={tierSSession}
        activeKcId="h_math.u07.t02.s2"
      />,
    );
    expect(screen.getByTestId("step-scaffold-diagram-toggle")).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.queryByTestId("step-scaffold-visualizer-iframe")).toBeNull();
  });

  it("4) WhiteboardLectureStage remounts KitLabIframe with fresh nonce on kpId change and carries data-wb-interactive='true'", async () => {
    const sharedHtml =
      "<!doctype html><html><body><div>Shared Kit</div></body></html>";
    const makeDeck = (kpId: string): WhiteboardLessonDeck => ({
      schema_version: 1,
      deck_id: `deck_${kpId}`,
      path_id: "path_j_math",
      kp_id: kpId,
      subject_id: "j_math",
      source_mode: "offline_compiled",
      total_frames: 1,
      estimated_minutes: 3,
      familiar_progress: 0.1,
      frames: [
        {
          frame_id: "f1",
          frame_index: 0,
          lesson_phase: "p1_hook",
          keypoint_zh: "几何演示",
          blocks: [
            {
              id: "kit_block",
              kind: "kit_lab",
              template_id: "math_geom_svg_v1",
              params: {},
              title: "几何实验",
              html: sharedHtml,
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            audio_url: null,
            spoken_narration_zh: "",
            duration_ms: 1000,
            captions: [],
          },
        },
      ],
    });

    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "j_math",
      path_id: "path_j_math",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-06T00:00:00Z",
    });
    mocks.fetchWhiteboardLessonDeck.mockImplementation((_pid, kpId: string) =>
      Promise.resolve(makeDeck(kpId)),
    );

    const { rerender } = render(
      <WhiteboardLectureStage pathId="path_j_math" kpId="j_math.u08.t01.s1" />,
    );
    const iframe1 = (await screen.findByTestId(
      "wb-kit-lab-iframe",
    )) as HTMLIFrameElement;
    const interactiveWrap = iframe1.closest('[data-wb-interactive="true"]');
    expect(interactiveWrap).not.toBeNull();
    const nonce1 = extractNonceFromSrcDoc(iframe1.getAttribute("srcdoc"));
    expect(nonce1).toMatch(/^[0-9a-f]{32}$/);

    // Switch kpId sharing identical template_id and HTML -> must remount with fresh nonce
    rerender(
      <WhiteboardLectureStage pathId="path_j_math" kpId="j_math.u08.t02.s1" />,
    );
    await waitFor(() => {
      const iframe2 = screen.getByTestId(
        "wb-kit-lab-iframe",
      ) as HTMLIFrameElement;
      const nonce2 = extractNonceFromSrcDoc(iframe2.getAttribute("srcdoc"));
      expect(nonce2).toMatch(/^[0-9a-f]{32}$/);
      expect(nonce2).not.toBe(nonce1);
    });
  });

  it("5) MasteryStudy normalizes \\(x²\\) and √(x²) in cleanOutlineTitleNoise and discards out-of-order scaffold launch responses", async () => {
    mocks.topic = {
      path_id: "path_h_math_clean",
      name: "高中数学",
      atlas_subject_id: "h_math",
      placement_completed: true,
      metadata: { status: "active", goal: "高中数学", description: "" },
      map: {
        name: "高中数学",
        counts: { mastered: 0, learning: 1, new: 1, total: 2 },
        due_reviews: 0,
        complete: false,
        modules: [
          {
            id: "u03",
            name: "幂指对 \\(x²\\) 函数",
            knowledge_points: [
              {
                id: "h_math.u03.t01.s1",
                name: "算术平方根化简 √(x²)=|x|",
                status: "learning",
                prerequisite_ids: [],
              },
              {
                id: "h_math.u03.t02.s1",
                name: "指数运算 \\(a^m\\)",
                status: "new",
                prerequisite_ids: [],
              },
            ],
          },
        ],
      },
      next: {
        action: "study",
        knowledge_point_id: "h_math.u03.t01.s1",
        knowledge_point_name: "算术平方根化简 √(x²)=|x|",
        reason: "",
      },
      sources: [],
      reviews: [],
      updated_at: 100,
    } as unknown as MasteryTopic;

    let resolveA!: (v: StepScaffoldSessionResponse) => void;
    let resolveB!: (v: StepScaffoldSessionResponse) => void;
    const pA = new Promise<StepScaffoldSessionResponse>((r) => {
      resolveA = r;
    });
    const pB = new Promise<StepScaffoldSessionResponse>((r) => {
      resolveB = r;
    });

    mocks.startStepScaffoldSession.mockImplementation(
      (_pid: string, req: { atlas_kc_id: string }) => {
        if (req.atlas_kc_id === "h_math.u03.t01.s1") return pA;
        return pB;
      },
    );

    const { container } = render(
      <MasteryStudy pathId="path_h_math_clean" initialStage="practice" />,
    );

    // Outline/header cleaned \(x²\) & √(x²) into KaTeX with zero raw \( or √(
    const outlineBtnB = await screen.findByTestId(
      "study-outline-point-h_math.u03.t02.s1",
    );
    expect(container.textContent).not.toContain("\\(");
    expect(container.textContent).not.toContain("√(");
    expect(container.querySelectorAll(".katex").length).toBeGreaterThan(0);

    // Launch KC A (in-flight), then immediately switch to KC B
    fireEvent.click(screen.getByTestId("launch-step-scaffold-btn"));
    fireEvent.click(outlineBtnB);

    // Resolve B first, then resolve stale A late
    await act(async () => {
      resolveB(
        makeStepSession({
          session_id: "sess_B",
          atlas_kc_id: "h_math.u03.t02.s1",
          unit_id: "u03",
          kc_name_zh: "指数运算目标卡片",
          visualizer_template_id: "hmath_exp_log_inv_v1",
          visualizer_html: "",
        }),
      );
      await Promise.resolve();
    });
    expect(await screen.findByTestId("step-scaffold-title")).toHaveTextContent(
      "指数运算目标卡片",
    );

    await act(async () => {
      resolveA(
        makeStepSession({
          session_id: "sess_A_stale",
          atlas_kc_id: "h_math.u03.t01.s1",
          unit_id: "u03",
          kc_name_zh: "过期响应卡片A",
          visualizer_html: "",
        }),
      );
      await Promise.resolve();
    });

    // Stale A MUST have been discarded by launchSeqRef
    expect(screen.getByTestId("step-scaffold-title")).toHaveTextContent(
      "指数运算目标卡片",
    );
    expect(screen.queryByText("过期响应卡片A")).toBeNull();
  });

  it("6) DiagramSvgFrame renders InlineMathText in both preview header and Modal lightbox title", async () => {
    const svg =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120"><rect x="10" y="10" width="80" height="40" fill="none" stroke="currentColor"/><circle cx="130" cy="60" r="20" fill="none" stroke="currentColor"/></svg>';
    render(<DiagramSvgFrame svg={svg} title="二次函数 $f(x)=x^2$" />);

    const frame = screen.getByTestId("diagram-svg-frame");
    expect(frame.querySelectorAll(".katex").length).toBeGreaterThan(0);
    expect(frame.textContent).not.toContain("$f(x)=x^2$");

    fireEvent.click(screen.getByTestId("diagram-zoom-btn"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading").querySelectorAll(".katex").length).toBeGreaterThan(0);
    expect(within(dialog).getByRole("heading").textContent).not.toContain("$f(x)=x^2$");
  });
});
