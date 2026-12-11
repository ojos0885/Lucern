import fs from "node:fs";
import path from "node:path";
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
import { SandboxedKitFrame } from "@/shared/ui/SandboxedKitFrame";
import { FormulaAnatomyCard } from "@/features/whiteboard/charts/FormulaAnatomyCard";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";
import type {
  StepScaffoldSessionResponse,
  StepSubmitResponse,
} from "@/lib/learning-api";

const mocks = vi.hoisted(() => ({
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn(),
  exportWhiteboardSvgToWiki: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/features/whiteboard/transport/whiteboard-api", async (orig) => {
  const actual =
    await orig<typeof import("@/features/whiteboard/transport/whiteboard-api")>();
  return {
    ...actual,
    fetchWhiteboardLessonDeck: mocks.fetchWhiteboardLessonDeck,
    listWhiteboardHighlights: mocks.listWhiteboardHighlights,
    exportWhiteboardSvgToWiki: mocks.exportWhiteboardSvgToWiki,
  };
});

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchOfflineKcPack: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (orig) => {
  const actual =
    await orig<typeof import("@/features/pedagogy/transport/guidance-policy-api")>();
  return {
    ...actual,
    getGuidancePolicy: vi.fn().mockResolvedValue(null),
  };
});

function extractNonce(srcdoc: string | null): string {
  const m = (srcdoc || "").match(
    /<meta\s+name=["']lucern-kit-nonce["']\s+content=["']([0-9a-f]{32})["']/i,
  );
  return m?.[1] ?? "";
}

function setDesktopViewport(width = 1280) {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: width,
  });
}

function make4FramePinnedDeck(): WhiteboardLessonDeck {
  const html =
    "<!doctype html><html><head><title>赵爽弦图实验室</title></head><body><div id='lab'>Lab</div></body></html>";
  const pinnedLab = {
    id: "pinned_zhaoshuang",
    kind: "kit_lab" as const,
    template_id: "math_geom_svg_v1",
    scene_id: "j_math.u08.t09.s1.zhaoshuang",
    params: { a: 3, b: 4 },
    step_keyframes: [
      { frame_index: 1, reveal_aux_up_to: 0, values: { a: 3, b: 4 } },
      {
        frame_index: 2,
        reveal_aux_up_to: 1,
        highlight_refs: ["leg_a", "leg_b"],
      },
      {
        frame_index: 3,
        reveal_aux_up_to: 2,
        highlight_refs: ["hyp_c"],
        values: { a: 3, b: 4 },
      },
      {
        frame_index: 4,
        reveal_aux_up_to: 2,
        values: { a: 3, b: 4 },
        highlight_refs: [],
      },
    ],
    title: "赵爽弦图实验室",
    html,
  };
  return {
    schema_version: 1,
    deck_id: "deck_zhaoshuang",
    path_id: "path_j_math",
    kp_id: "j_math.u08.t09.s1",
    subject_id: "j_math",
    source_mode: "offline_compiled",
    total_frames: 4,
    estimated_minutes: 4,
    familiar_progress: 0.25,
    persistent_visual: pinnedLab,
    pinned_lab: pinnedLab,
    frames: [1, 2, 3, 4].map((idx) => ({
      frame_id: `f${idx}`,
      frame_index: idx,
      lesson_phase: idx === 1 ? "p1_hook" : idx === 4 ? "p3_l0_demo" : "p2_build",
      keypoint_zh: `第 ${idx} 帧要点`,
      blocks: [
        {
          id: `anatomy_${idx}`,
          kind: "micro_chart",
          chart_type: "formula_anatomy_card",
          title_zh: "勾股定理公式解剖",
          normalized_spec: {
            kind: "formula_anatomy_card",
            title_zh: "勾股定理公式解剖",
            intuition_one_liner_zh: "面积恒等证明",
            hero_formula_latex: "a^2 + b^2 = c^2",
            symbol_breakdowns: [
              {
                symbol_latex: "a",
                role_label_zh: "短直角边",
                explanation_zh: "直角三角形较短直角边",
                semantic_tone: "focal",
                byrne_ref: "leg_a",
              },
              {
                symbol_latex: "b",
                role_label_zh: "长直角边",
                explanation_zh: "直角三角形较长直角边",
                semantic_tone: "info",
                byrne_ref: "leg_b",
              },
              {
                symbol_latex: "c",
                role_label_zh: "斜边",
                explanation_zh: "弦图外围正方形边长",
                semantic_tone: "ok",
                byrne_ref: "hyp_c",
              },
            ],
          },
          downloadable: true,
          pinnable: true,
        },
      ],
      narration: {
        tts_fallback_mode: "silent_timer",
        audio_url: null,
        spoken_narration_zh: `第 ${idx} 帧讲解`,
        duration_ms: 2500,
        captions: [],
      },
    })),
  };
}

function makeStepSession(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "sess_g5_ce",
    path_id: "path_j_math",
    problem_id: "prob_abs_1",
    atlas_kc_id: "j_math.u01.t03.s1",
    subject_id: "j_math",
    unit_id: "u01",
    kc_name_zh: "绝对值和的几何意义",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "practiced_assisted",
    stem_zh: "求 $|x+2|+|x-4|$ 的最小值。",
    stem_en: "Find the minimum of $|x+2|+|x-4|$.",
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
        kc_id: "j_math.u01.t03.s1",
        prompt_zh: "写出最小值",
        prompt_en: "Enter the minimum value",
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
    visualizer_template_id: "math_numline_abs_v1",
    visualizer_html:
      "<!doctype html><html><head><title>数轴绝对值</title></head><body><main><div>Kit</div></main></body></html>",
    diagram_svg: "",
    ...overrides,
  };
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
  vi.useRealTimers();
  vi.clearAllMocks();
  setDesktopViewport(1280);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("G5 Track T3: SandboxedKitFrame v2, Pinned 4-Frame Lab, Byrne Highlight, Wiki Export & Counterexample Zero-Pollution", () => {
  it("1) SandboxedKitFrame v2 enforces source/origin/nonce/64KiB guards, sanitizes lk:svg-snapshot, replays on lk:ready, and drives Host->Lab messages", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const addListenerSpy = vi.spyOn(window, "addEventListener");
    const onReady = vi.fn();
    const onHover = vi.fn();
    const onChallenge = vi.fn();
    const onSvgSnapshot = vi.fn();

    const html = "<!doctype html><html><head><title>V2</title></head><body><div>OK</div></body></html>";
    const { rerender } = render(
      <SandboxedKitFrame
        html={html}
        title="Kit V2"
        testId="kit-v2"
        kitParams={{ a: 3 }}
        keyframe={{ frame_index: 1, reveal_aux_up_to: 0, values: { a: 3 } }}
        highlightRefs={["leg_a"]}
        onReady={onReady}
        onHover={onHover}
        onChallenge={onChallenge}
        onSvgSnapshot={onSvgSnapshot}
      />,
    );

    await waitFor(() => {
      expect(addListenerSpy.mock.calls.some(([type]) => type === "message")).toBe(true);
    });

    const iframe = screen.getByTestId("kit-v2") as HTMLIFrameElement;
    const nonce = extractNonce(iframe.getAttribute("srcdoc"));
    const win = iframe.contentWindow!;
    const postSpy = vi.spyOn(win, "postMessage");

    // Reject wrong nonce, wrong origin, wrong source, and > 65,536 B payload
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { v: 2, type: "lk:height", height: 700, nonce: "bad-nonce" },
          source: win,
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { v: 2, type: "lk:height", height: 700, nonce },
          source: win,
          origin: "https://evil.example",
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { v: 2, type: "lk:height", height: 700, nonce },
          source: window,
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lk:height", height: 777, nonce },
          source: win,
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lk:hover", refs: ["missing_v2"], nonce },
          source: win,
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          v: 2,
          data: {
            v: 2,
            type: "lk:svg-snapshot",
            request_id: "r-big",
            svg: `<svg xmlns="http://www.w3.org/2000/svg">${"a".repeat(70000)}</svg>`,
            nonce,
          },
          source: win,
        } as MessageEventInit),
      );
    });
    expect(iframe.style.height).toBe("360px");
    expect(onHover).not.toHaveBeenCalled();
    expect(onSvgSnapshot).not.toHaveBeenCalled();

    // Accept valid lk:height clamped to [260, 2400]
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { v: 2, type: "lk:height", height: 120, nonce },
          source: win,
        }),
      );
    });
    await waitFor(() => expect(iframe.style.height).toBe("260px"));

    // lk:ready triggers onReady and replays queued keyframe / highlight / set-params
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:ready",
            kit_id: "k1",
            engine: "euclid2d",
            capabilities: ["2d", "byrne", "export-svg"],
            nonce,
          },
          source: win,
        }),
      );
    });
    expect(onReady).toHaveBeenCalledWith({
      kitId: "k1",
      engine: "euclid2d",
      capabilities: ["2d", "byrne", "export-svg"],
    });
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({ v: 2, type: "lk:keyframe", frame_index: 1, nonce }),
      "*",
    );
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({ v: 2, type: "lk:highlight", refs: ["leg_a"], nonce }),
      "*",
    );
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({ v: 2, type: "lk:set-params", values: { a: 3 }, nonce }),
      "*",
    );
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({ type: "lucern-kit-params", params: { a: 3 }, nonce }),
      "*",
    );

    // lk:hover & lk:challenge (zero network calls)
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { v: 2, type: "lk:hover", refs: ["hyp_c"], nonce },
          source: win,
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:challenge",
            scene_id: "s1",
            passed: true,
            mutates_mastery: false,
            nonce,
          },
          source: win,
        }),
      );
    });
    expect(onHover).toHaveBeenCalledWith(["hyp_c"]);
    expect(onChallenge).toHaveBeenCalledWith({ sceneId: "s1", passed: true });
    expect(fetchSpy).not.toHaveBeenCalled();

    // lk:svg-snapshot sanitizes evil tags/attrs before calling onSvgSnapshot
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:svg-snapshot",
            request_id: "req-1",
            svg: '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(2)</script><path d="M0 0L10 10" stroke="#1e1b18"/></svg>',
            nonce,
          },
          source: win,
        }),
      );
    });
    expect(onSvgSnapshot).toHaveBeenCalledTimes(1);
    const [reqId, safeSvg] = onSvgSnapshot.mock.calls[0];
    expect(reqId).toBe("req-1");
    expect(safeSvg).toContain("<svg");
    expect(safeSvg).not.toMatch(/<script|onload=/i);

    // exportRequestId triggers lk:export-svg
    rerender(
      <SandboxedKitFrame
        html={html}
        title="Kit V2"
        testId="kit-v2"
        exportRequestId="exp-42"
        onReady={onReady}
        onHover={onHover}
        onChallenge={onChallenge}
        onSvgSnapshot={onSvgSnapshot}
      />,
    );
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        v: 2,
        type: "lk:export-svg",
        request_id: "exp-42",
        resolved_theme: "light",
        nonce,
      }),
      "*",
    );
  });

  it("2) WhiteboardLectureStage mounts single pinned_lab outside scale() canvas across 4 frames, syncs bidirectional Byrne highlight, gates export-svg Wiki ingest, and keeps lk:challenge 0-API", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const addListenerSpy = vi.spyOn(window, "addEventListener");
    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(make4FramePinnedDeck());
    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.exportWhiteboardSvgToWiki.mockResolvedValue({
      ingest_id: "ing_1",
      target_page_key: "subjects/j_math/j_math.u08.t09.s1",
      deduplicated: false,
      mutates_verified_mastered: false,
      mutates_fsrs: false,
    });

    render(
      <WhiteboardLectureStage
        pathId="path_j_math"
        kpId="j_math.u08.t09.s1"
        kpTitle="勾股定理"
      />,
    );

    const pinnedPanel = await screen.findByTestId("wb-pinned-lab-panel");
    const iframe = screen.getByTestId("wb-kit-lab-iframe") as HTMLIFrameElement;
    // Mounted outside .wb-viewport-canvas scale() layer
    expect(iframe.closest(".wb-viewport-canvas")).toBeNull();
    expect(pinnedPanel.contains(iframe)).toBe(true);
    expect(screen.queryAllByTestId("wb-kit-lab-iframe")).toHaveLength(1);

    await waitFor(() => {
      expect(addListenerSpy.mock.calls.some(([type]) => type === "message")).toBe(true);
    });

    const nonce = extractNonce(iframe.getAttribute("srcdoc"));
    const win = iframe.contentWindow!;
    const postSpy = vi.spyOn(win, "postMessage");

    // Export button MUST be hidden before lk:ready declares "export-svg"
    expect(screen.queryByTestId("wb-export-svg-wiki-btn")).toBeNull();

    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:ready",
            kit_id: "math_geom_svg_v1",
            engine: "euclid2d",
            capabilities: ["2d", "byrne", "export-svg", "sandbox"],
            nonce,
          },
          source: win,
        }),
      );
    });
    expect(await screen.findByTestId("wb-export-svg-wiki-btn")).toBeInTheDocument();

    // Advance Frame 1 -> 2 -> 3 -> 4: same iframe node & same nonce (0 reload), sends lk:keyframe
    const nextBtn = screen.getByTestId("wb-subtitle-next-frame-btn");
    fireEvent.click(nextBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          v: 2,
          type: "lk:keyframe",
          frame_index: 2,
          reveal_aux_up_to: 1,
          highlight_refs: ["leg_a", "leg_b"],
          nonce,
        }),
        "*",
      );
    });
    // Frame 2 keyframe highlight_refs lights FormulaAnatomyCard chips leg_a & leg_b
    const legAChip = document.querySelector('[data-byrne-ref="leg_a"]')!;
    const hypCChip = document.querySelector('[data-byrne-ref="hyp_c"]')!;
    expect(legAChip).toHaveAttribute("data-byrne-lit", "true");
    expect(hypCChip).not.toHaveAttribute("data-byrne-lit", "true");

    // Bidirectional: lk:hover from lab lights hyp_c chip
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { v: 2, type: "lk:hover", refs: ["hyp_c"], nonce },
          source: win,
        }),
      );
    });
    await waitFor(() => {
      expect(hypCChip).toHaveAttribute("data-byrne-lit", "true");
    });

    // Hovering FormulaAnatomyCard chip leg_a emits lk:highlight to lab
    fireEvent.mouseEnter(legAChip);
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        v: 2,
        type: "lk:highlight",
        refs: ["leg_a"],
        nonce,
      }),
      "*",
    );
    fireEvent.mouseLeave(legAChip);
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        v: 2,
        type: "lk:highlight",
        refs: null,
        nonce,
      }),
      "*",
    );

    fireEvent.click(nextBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        expect.objectContaining({ v: 2, type: "lk:keyframe", frame_index: 3, nonce }),
        "*",
      );
    });
    fireEvent.click(nextBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        expect.objectContaining({ v: 2, type: "lk:keyframe", frame_index: 4, nonce }),
        "*",
      );
    });
    expect(screen.getByTestId("wb-kit-lab-iframe")).toBe(iframe);
    expect(extractNonce(iframe.getAttribute("srcdoc"))).toBe(nonce);

    // lk:challenge updates local badge with ZERO fetch/API calls
    const fetchCountBeforeChallenge = fetchSpy.mock.calls.length;
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:challenge",
            scene_id: "j_math.u08.t09.s1.zhaoshuang",
            passed: true,
            mutates_mastery: false,
            nonce,
          },
          source: win,
        }),
      );
    });
    expect(screen.getByTestId("wb-kit-challenge-badge")).toHaveTextContent(
      appZh["whiteboard.kitChallengePassed"],
    );
    expect(fetchSpy.mock.calls.length).toBe(fetchCountBeforeChallenge);

    // Save SVG to Wiki -> sends lk:export-svg -> receives lk:svg-snapshot -> calls POST /api/wiki/ingest
    fireEvent.click(screen.getByTestId("wb-export-svg-wiki-btn"));
    const exportCall = postSpy.mock.calls.find(
      ([msg]) => (msg as { type?: string })?.type === "lk:export-svg",
    );
    expect(exportCall).toBeDefined();
    const exportReqId = (exportCall![0] as { request_id: string }).request_id;

    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:svg-snapshot",
            request_id: exportReqId,
            svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="20" fill="#a84b18"/><script>bad()</script></svg>',
            nonce,
          },
          source: win,
        }),
      );
    });

    await waitFor(() => {
      expect(mocks.exportWhiteboardSvgToWiki).toHaveBeenCalledWith(
        expect.objectContaining({
          source_kind: "manual_clip",
          target_kc_id: "j_math.u08.t09.s1",
          idempotency_key: expect.stringMatching(/^kit-svg:j_math\.u08\.t09\.s1:[0-9a-f]{8}$/),
          excerpt_markdown: expect.stringMatching(/^```svg\n<svg[\s\S]*<\/svg>\n```$/),
        }),
        undefined,
      );
    });
    expect(mocks.exportWhiteboardSvgToWiki.mock.calls[0][0].excerpt_markdown).not.toContain(
      "<script",
    );
    expect(await screen.findByTestId("wb-wiki-svg-saved-toast")).toBeInTheDocument();
  });

  it("3) StepScaffoldCard renders step-apply-counterexample-btn on misconception wrong answer, opens diagram with lk:set-params, and triggers ZERO mastery/submit calls", async () => {
    const presetsPath = path.resolve(
      __dirname,
      "../../../deeptutor/learning/atlas/kit_v2/counterexample_presets.json",
    );
    const presets = JSON.parse(fs.readFileSync(presetsPath, "utf8")) as Array<{
      misconception_code: string;
    }>;
    expect(presets.length).toBe(24);

    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const wrongResponse: StepSubmitResponse = {
      session_id: "sess_g5_ce",
      step_id: "s1",
      step_index: 1,
      is_correct: false,
      sub_scaffold_correct: null,
      hint_level_used: 0,
      misconception_code: "jm_abs_sum_min_mid_err",
      misconception_tag_zh: "误把外部点当最小值",
      bridge_zh: "检查区间内外点的距离和变化。",
      bridge_en: "Check distance sum inside vs outside the interval.",
      feedback_zh: "再看数轴上的距离之和。",
      feedback_en: "Check the sum on the number line.",
      grading_tier: "rule",
      next_step_index: 0,
      session_completed: false,
      independent_pass: false,
      mastery_updated: false,
      mastery_tier: "practiced_assisted",
      verified_attempts_incremented: false,
      phase: "p4_l1_scaffold",
      rollback_target_phase: "",
      rollback_step_index: null,
      confidence: null,
      cbm_quadrant: "",
    };
    const onSubmitStep = vi.fn().mockResolvedValue(wrongResponse);

    render(
      <StepScaffoldCard
        pathId="path_j_math"
        session={makeStepSession()}
        onSubmitStep={onSubmitStep}
      />,
    );

    // Non-Tier-S diagram starts collapsed
    expect(screen.queryByTestId("step-scaffold-visualizer-iframe")).toBeNull();

    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "8" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));

    const applyBtn = await screen.findByTestId("step-apply-counterexample-btn");
    expect(applyBtn).toHaveTextContent(appZh["phase4_5.stepCard.showCounterexampleBtn"]);

    const fetchCallsAfterSubmit = fetchSpy.mock.calls.length;
    const submitCallsBeforeClick = onSubmitStep.mock.calls.length;

    fireEvent.click(applyBtn);

    const iframe = await screen.findByTestId(
      "step-scaffold-visualizer-iframe",
    ) as HTMLIFrameElement;
    const nonce = extractNonce(iframe.getAttribute("srcdoc"));
    const win = iframe.contentWindow!;
    const postSpy = vi.spyOn(win, "postMessage");

    // Simulate lk:ready -> replays queued kitParams (lk:set-params + lucern-kit-params)
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:ready",
            kit_id: "math_numline_abs_v1",
            engine: "html_kit_v2",
            capabilities: ["2d"],
            nonce,
          },
          source: win,
        }),
      );
    });

    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        v: 2,
        type: "lk:set-params",
        values: { mode: "abs", a: -2, b: 4, x: 5 },
        nonce,
      }),
      "*",
    );
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        type: "lucern-kit-params",
        params: { mode: "abs", a: -2, b: 4, x: 5 },
        nonce,
      }),
      "*",
    );
    expect(screen.getByTestId("step-counterexample-explanation")).toHaveTextContent(
      "[-2, 4]",
    );

    // lk:challenge updates local badge with ZERO network calls
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            v: 2,
            type: "lk:challenge",
            scene_id: "math_numline_abs_v1",
            passed: false,
            mutates_mastery: false,
            nonce,
          },
          source: win,
        }),
      );
    });
    expect(screen.getByTestId("step-kit-challenge-badge")).toHaveTextContent(
      appZh["phase4_5.stepCard.kitChallengeRetry"],
    );

    // Zero extra mastery/submit/FSRS calls
    expect(onSubmitStep).toHaveBeenCalledTimes(submitCallsBeforeClick);
    expect(fetchSpy.mock.calls.length).toBe(fetchCallsAfterSubmit);
  });

  it("4) FormulaAnatomyCard handles focus/blur/hover on byrne_ref chips with warm-paper tokens", () => {
    const onByrneHover = vi.fn();
    const { container } = render(
      <FormulaAnatomyCard
        spec={{
          kind: "formula_anatomy_card",
          title_zh: "勾股定理",
          intuition_one_liner_zh: "直角边与斜边",
          hero_formula_latex: "a^2+b^2=c^2",
          symbol_breakdowns: [
            {
              symbol_latex: "a",
              role_label_zh: "直角边",
              explanation_zh: "短边",
              semantic_tone: "focal",
              byrne_ref: "leg_a",
            },
          ],
        }}
        activeByrneRefs={["leg_a"]}
        onByrneHover={onByrneHover}
      />,
    );

    const chip = container.querySelector('[data-byrne-ref="leg_a"]')!;
    expect(chip).toHaveAttribute("data-byrne-lit", "true");
    fireEvent.focus(chip);
    expect(onByrneHover).toHaveBeenCalledWith(["leg_a"]);
    fireEvent.blur(chip);
    expect(onByrneHover).toHaveBeenCalledWith(null);
  });
});
