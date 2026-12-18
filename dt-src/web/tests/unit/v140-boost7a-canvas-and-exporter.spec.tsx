import React, { useState } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import {
  clampFloatingPosition,
  useWhiteboardViewport,
} from "@/features/whiteboard/hooks/useWhiteboardViewport";
import {
  CollapsibleDerivationDivider,
  WashiPitfallSticky,
  WhiteboardCanvasControlsPill,
  type WhiteboardPaperSurface,
} from "@/features/whiteboard/components/WhiteboardCanvasControlsPill";
import {
  MotionKaraokeRenderer,
  computeStrokeRevealState,
  evaluateKitParamInterpolations,
  interpolateCameraState,
} from "@/features/whiteboard/components/MotionKaraokeRenderer";
import {
  IsoBmffAvcMp4Muxer,
  buildOfflineInteractiveHtml,
  exportLectureToMp4,
  type MotionSceneDeck,
  type MotionSceneFrame,
} from "@/features/whiteboard/lib/offline-lecture-exporter";

beforeAll(() => {
  initI18n("zh");
});

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function makeSampleMotionFrame(): MotionSceneFrame {
  return {
    frame_id: "f1",
    frame_index: 1,
    lesson_phase: "p2_build",
    keypoint_zh: "圆周角等于同弧所对圆心角的一半",
    duration_ms: 4000,
    blocks: [
      {
        id: "b_head",
        kind: "concept_heading",
        title: "圆周角定理推导",
        subtitle: "动点沿圆弧滑动时的不变量",
      },
      {
        id: "b_svg",
        kind: "diagram_svg",
        caption: "圆周角几何图解",
        downloadable: true,
        svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200"><circle id="arc_circle" cx="160" cy="100" r="60" fill="none" stroke="#a84b18" stroke-width="2" /><line id="radius_vec" x1="160" y1="100" x2="220" y2="100" stroke="#1e4e79" stroke-width="2" /></svg>',
      },
      {
        id: "b_formula",
        kind: "micro_chart",
        chart_type: "formula_anatomy_card",
        title_zh: "半角公式拆解",
        downloadable: true,
        pinnable: true,
        normalized_spec: {
          kind: "formula_anatomy_card",
          title_zh: "半角公式拆解",
          intuition_one_liner_zh: "同弧所对圆周角恒为圆心角一半",
          hero_formula_latex: "\\alpha = \\frac{1}{2}\\theta",
          symbol_breakdowns: [
            {
              symbol_latex: "\\alpha",
              role_label_zh: "圆周角",
              explanation_zh: "顶点在圆周上",
              semantic_tone: "focal",
              byrne_ref: "sym_alpha",
            },
            {
              symbol_latex: "\\theta",
              role_label_zh: "圆心角",
              explanation_zh: "顶点在圆心",
              semantic_tone: "info",
              byrne_ref: "sym_theta",
            },
          ],
        },
      },
    ],
    narration: {
      tts_fallback_mode: "silent_timer",
      spoken_narration_zh: "先观察圆周角阿尔法，再对比圆心角西塔。",
      subtitle_zh: "圆周角 $\\alpha$ 与圆心角 $\\theta$。",
      duration_ms: 4000,
      captions: [
        {
          cue_id: "c1",
          block_id: "b_formula",
          start_ms: 0,
          end_ms: 4000,
          text: "观察圆周角阿尔法与圆心角西塔。",
        },
      ],
    },
    quick_check: {
      check_id: "qc1",
      kc_id: "kc_geo",
      question_zh: "圆心角 100° 时圆周角是多少度？",
      expected_answer_canonical: "50°",
      accepted_variants: ["50"],
      anchor_frame_id: "f1",
      anchor_block_id: "b_formula",
    },
    word_timings: [
      { word: "先观察", start_ms: 0, end_ms: 800, formula_token_id: null },
      { word: "圆周角α", start_ms: 800, end_ms: 2000, formula_token_id: "sym_alpha" },
      { word: "等于一半", start_ms: 2000, end_ms: 2800, formula_token_id: null },
      { word: "圆心角θ", start_ms: 2800, end_ms: 4000, formula_token_id: "sym_theta" },
    ],
    camera_keyframes: [
      { at_ms: 0, focus_block_id: "b_head", zoom: 1.0, tx: 0, ty: 0, easing: "ease_out" },
      { at_ms: 2000, focus_block_id: "b_svg", zoom: 1.2, tx: -40, ty: 20, easing: "linear" },
      { at_ms: 4000, focus_block_id: null, zoom: 1.0, tx: 0, ty: 0, easing: "ease_out" },
    ],
    svg_stroke_reveals: [
      { element_id: "arc_circle", start_ms: 0, duration_ms: 1000, path_length_hint: 377, easing: "linear" },
      { element_id: "radius_vec", start_ms: 1000, duration_ms: 1000, path_length_hint: 60, easing: "linear" },
    ],
    kit_param_interpolations: [
      {
        kit_id: "circle_arc_01",
        param_name: "theta",
        from_value: 20,
        to_value: 140,
        start_ms: 0,
        end_ms: 4000,
        easing: "linear",
      },
    ],
  };
}

function makeSampleMotionDeck(): MotionSceneDeck {
  const f1 = makeSampleMotionFrame();
  return {
    schema_version: 2,
    base_schema_version: 1,
    deck_id: "deck_boost7a_fe",
    path_id: "path_geo",
    kp_id: "j_math.geo.circle",
    source_mode: "offline_compiled",
    total_frames: 1,
    estimated_minutes: 2,
    frames: [f1],
    total_duration_ms: 4000,
    canvas_width: 1000,
    canvas_height: 563,
  };
}

function ViewportHarness({
  initialLocked = false,
  requireSpaceToPan = false,
  onInteractiveClick,
}: {
  initialLocked?: boolean;
  requireSpaceToPan?: boolean;
  onInteractiveClick?: () => void;
}) {
  const {
    containerRef,
    canvasRef,
    containerStyle,
    bindContainerProps,
    canvasStyle,
    viewport,
    panCursor,
    locked,
    toggleLocked,
  } = useWhiteboardViewport({ initialLocked, requireSpaceToPan });
  return (
    <div>
      <div
        ref={containerRef}
        data-testid="vp-container"
        style={containerStyle}
        {...bindContainerProps}
      >
        <div
          ref={canvasRef}
          data-testid="vp-canvas"
          style={canvasStyle}
          data-tx={String(viewport.tx)}
          data-ty={String(viewport.ty)}
          data-zoom={String(viewport.zoom)}
          data-cursor={panCursor}
        >
          <div data-testid="inner-card">Board Card</div>
          <button
            type="button"
            data-testid="interactive-btn"
            onClick={onInteractiveClick}
          >
            Click Me
          </button>
          <input data-testid="note-input" aria-label="Note input" />
          <div
            data-testid="ce-empty"
            ref={(el) => {
              el?.setAttribute("contenteditable", "");
            }}
          >
            <span data-testid="ce-empty-child">Editable empty attr</span>
          </div>
          <div
            data-testid="ce-plain"
            contentEditable="plaintext-only"
            suppressContentEditableWarning
          >
            Editable plaintext-only
          </div>
          <div contentEditable="true" suppressContentEditableWarning>
            <div
              data-testid="ce-false-island"
              contentEditable={false}
              suppressContentEditableWarning
            >
              Non-editable island
            </div>
          </div>
        </div>
      </div>
      <button
        type="button"
        data-testid="toggle-lock-btn"
        onClick={toggleLocked}
      >
        {locked ? "locked" : "unlocked"}
      </button>
    </div>
  );
}

describe("v1.4.0 Boost #7A: Viewport Space+Drag, Lock, and Clamp", () => {
  it("supports Space + drag panning and ignores Space while focused in text input", () => {
    render(<ViewportHarness requireSpaceToPan />);
    const container = screen.getByTestId("vp-container");
    const canvas = screen.getByTestId("vp-canvas");
    const innerCard = screen.getByTestId("inner-card");
    const input = screen.getByTestId("note-input");

    // Without Space held (requireSpaceToPan=true), drag does not pan
    fireEvent.pointerDown(container, { pointerId: 1, button: 0, pointerType: "mouse", clientX: 100, clientY: 100 });
    fireEvent.pointerMove(container, { pointerId: 1, clientX: 160, clientY: 140 });
    fireEvent.pointerUp(container, { pointerId: 1, clientX: 160, clientY: 140 });
    expect(canvas.getAttribute("data-tx")).toBe("0");

    // Typing Space inside an input must NOT activate grab mode
    input.focus();
    fireEvent.keyDown(input, { key: " ", code: "Space" });
    expect(container.getAttribute("data-wb-space-pan")).toBe("false");
    input.blur();

    // Holding Space on non-editable focus enters grab mode & enables panning even over inner cards
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    expect(container.getAttribute("data-wb-space-pan")).toBe("true");
    expect(canvas.getAttribute("data-cursor")).toBe("grab");

    fireEvent.pointerDown(innerCard, { pointerId: 2, button: 0, pointerType: "mouse", clientX: 200, clientY: 150 });
    expect(canvas.getAttribute("data-cursor")).toBe("grabbing");
    fireEvent.pointerMove(container, { pointerId: 2, clientX: 285, clientY: 195 });
    expect(canvas.getAttribute("data-tx")).toBe("85");
    expect(canvas.getAttribute("data-ty")).toBe("45");

    fireEvent.pointerUp(container, { pointerId: 2, clientX: 285, clientY: 195 });
    fireEvent.keyUp(window, { key: " ", code: "Space" });
    expect(container.getAttribute("data-wb-space-pan")).toBe("false");
    expect(canvas.getAttribute("data-cursor")).toBe("default");
  });

  it("excludes contenteditable='' and contenteditable='plaintext-only' consistently in Space-pan pointerDown and normal drag", () => {
    render(<ViewportHarness />);
    const container = screen.getByTestId("vp-container");
    const canvas = screen.getByTestId("vp-canvas");
    const ceEmpty = screen.getByTestId("ce-empty");
    const ceEmptyChild = screen.getByTestId("ce-empty-child");
    const cePlain = screen.getByTestId("ce-plain");
    const ceFalseIsland = screen.getByTestId("ce-false-island");

    // Verify exact DOM contenteditable attributes rendered by React
    expect(ceEmpty.getAttribute("contenteditable")).toBe("");
    expect(cePlain.getAttribute("contenteditable")).toBe("plaintext-only");
    expect(ceFalseIsland.getAttribute("contenteditable")).toBe("false");

    // Enter Space-pan mode while focus is on document body
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    expect(container.getAttribute("data-wb-space-pan")).toBe("true");

    // Dragging on contenteditable="" (or its child) must NOT pan in Space mode
    fireEvent.pointerDown(ceEmpty, { pointerId: 10, button: 0, pointerType: "mouse", clientX: 100, clientY: 100 });
    fireEvent.pointerMove(container, { pointerId: 10, clientX: 180, clientY: 160 });
    fireEvent.pointerUp(container, { pointerId: 10, clientX: 180, clientY: 160 });
    expect(canvas.getAttribute("data-tx")).toBe("0");
    expect(canvas.getAttribute("data-ty")).toBe("0");

    fireEvent.pointerDown(ceEmptyChild, { pointerId: 11, button: 0, pointerType: "mouse", clientX: 100, clientY: 100 });
    fireEvent.pointerMove(container, { pointerId: 11, clientX: 180, clientY: 160 });
    fireEvent.pointerUp(container, { pointerId: 11, clientX: 180, clientY: 160 });
    expect(canvas.getAttribute("data-tx")).toBe("0");

    // Dragging on contenteditable="plaintext-only" must NOT pan in Space mode
    fireEvent.pointerDown(cePlain, { pointerId: 12, button: 0, pointerType: "mouse", clientX: 100, clientY: 100 });
    fireEvent.pointerMove(container, { pointerId: 12, clientX: 210, clientY: 175 });
    fireEvent.pointerUp(container, { pointerId: 12, clientX: 210, clientY: 175 });
    expect(canvas.getAttribute("data-tx")).toBe("0");
    expect(canvas.getAttribute("data-ty")).toBe("0");

    // Dragging on a contenteditable="false" island inside contenteditable="true" CAN pan in Space mode
    fireEvent.pointerDown(ceFalseIsland, { pointerId: 13, button: 0, pointerType: "mouse", clientX: 100, clientY: 100 });
    fireEvent.pointerMove(container, { pointerId: 13, clientX: 145, clientY: 130 });
    fireEvent.pointerUp(container, { pointerId: 13, clientX: 145, clientY: 130 });
    expect(canvas.getAttribute("data-tx")).toBe("45");
    expect(canvas.getAttribute("data-ty")).toBe("30");

    // Exit Space mode and verify normal drag on contenteditable="" / plaintext-only also does not pan
    fireEvent.keyUp(window, { key: " ", code: "Space" });
    fireEvent.pointerDown(cePlain, { pointerId: 14, button: 0, pointerType: "mouse", clientX: 100, clientY: 100 });
    fireEvent.pointerMove(container, { pointerId: 14, clientX: 250, clientY: 250 });
    fireEvent.pointerUp(container, { pointerId: 14, clientX: 250, clientY: 250 });
    expect(canvas.getAttribute("data-tx")).toBe("45");
    expect(canvas.getAttribute("data-ty")).toBe("30");
  });

  it("blocks drag, Space+drag, double-click reset, and Ctrl+wheel zoom when locked while preserving interactive buttons", () => {
    const onBtn = vi.fn();
    render(<ViewportHarness onInteractiveClick={onBtn} />);
    const container = screen.getByTestId("vp-container");
    const canvas = screen.getByTestId("vp-canvas");
    const lockBtn = screen.getByTestId("toggle-lock-btn");

    // Pan slightly while unlocked first so we can verify double-click is blocked when locked
    fireEvent.pointerDown(container, { pointerId: 1, button: 0, pointerType: "mouse", clientX: 50, clientY: 50 });
    fireEvent.pointerMove(container, { pointerId: 1, clientX: 110, clientY: 90 });
    fireEvent.pointerUp(container, { pointerId: 1, clientX: 110, clientY: 90 });
    expect(canvas.getAttribute("data-tx")).toBe("60");
    expect(canvas.getAttribute("data-ty")).toBe("40");

    // Engage anti-accidental-touch lock
    fireEvent.click(lockBtn);
    expect(container.getAttribute("data-wb-locked")).toBe("true");

    // Drag blocked
    fireEvent.pointerDown(container, { pointerId: 2, button: 0, pointerType: "mouse", clientX: 100, clientY: 100 });
    fireEvent.pointerMove(container, { pointerId: 2, clientX: 300, clientY: 300 });
    fireEvent.pointerUp(container, { pointerId: 2, clientX: 300, clientY: 300 });
    expect(canvas.getAttribute("data-tx")).toBe("60");
    expect(canvas.getAttribute("data-ty")).toBe("40");

    // Space pan blocked
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    expect(container.getAttribute("data-wb-space-pan")).toBe("false");

    // Double-click reset blocked
    fireEvent.doubleClick(container);
    expect(canvas.getAttribute("data-tx")).toBe("60");

    // Ctrl+wheel zoom blocked
    fireEvent.wheel(container, { ctrlKey: true, deltaY: -120, clientX: 200, clientY: 200 });
    expect(canvas.getAttribute("data-zoom")).toBe("1");

    // Interactive buttons remain clickable
    fireEvent.click(screen.getByTestId("interactive-btn"));
    expect(onBtn).toHaveBeenCalledTimes(1);
  });

  it("resets transient Space/panning state when controlled locked toggles true -> false and prevents pinch zoom when locked", () => {
    function ControlledLockHarness({ locked }: { locked: boolean }) {
      const { containerRef, bindContainerProps, panCursor, isSpacePressed, viewport } =
        useWhiteboardViewport({ locked, requireSpaceToPan: true });
      return (
        <div
          ref={containerRef}
          data-testid="ctrl-container"
          data-cursor={panCursor}
          data-space={String(isSpacePressed)}
          data-panning={String(viewport.isPanning)}
          {...bindContainerProps}
        >
          <button type="button" data-testid="nested-focus-btn">
            <span data-testid="nested-btn-label">Play</span>
          </button>
        </div>
      );
    }

    const { rerender } = render(<ControlledLockHarness locked={false} />);
    const container = screen.getByTestId("ctrl-container");

    // Focused native button ignores Space even when target is a child span
    const btn = screen.getByTestId("nested-focus-btn");
    btn.focus();
    fireEvent.keyDown(screen.getByTestId("nested-btn-label"), { key: " ", code: "Space" });
    expect(container.getAttribute("data-space")).toBe("false");
    btn.blur();

    // Hold Space + start panning, then parent switches locked=true and later locked=false
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    fireEvent.pointerDown(container, { pointerId: 7, button: 0, pointerType: "mouse", clientX: 50, clientY: 50 });
    expect(container.getAttribute("data-panning")).toBe("true");

    rerender(<ControlledLockHarness locked={true} />);
    expect(container.getAttribute("data-space")).toBe("false");
    expect(container.getAttribute("data-panning")).toBe("false");

    // Ctrl+wheel while locked still calls preventDefault so accidental trackpad pinch cannot zoom the page
    const wheelEv = new WheelEvent("wheel", { ctrlKey: true, deltaY: -120, cancelable: true, bubbles: true });
    container.dispatchEvent(wheelEv);
    expect(wheelEv.defaultPrevented).toBe(true);

    // Unlocking afterwards must NOT resurrect stale Space/panning state
    rerender(<ControlledLockHarness locked={false} />);
    expect(container.getAttribute("data-space")).toBe("false");
    expect(container.getAttribute("data-panning")).toBe("false");
    expect(container.getAttribute("data-cursor")).toBe("default");
  });

  it("clamps floating positions strictly across all 4 viewport boundaries and tiny/NaN edge cases", () => {
    const panel = { width: 320, height: 48 };
    const viewport = { width: 1280, height: 720 };
    const margin = 16;

    // Left boundary overflow
    expect(clampFloatingPosition({ x: -240, y: 200 }, panel, viewport, margin)).toEqual({
      x: 16,
      y: 200,
    });
    // Top boundary overflow
    expect(clampFloatingPosition({ x: 300, y: -90 }, panel, viewport, margin)).toEqual({
      x: 300,
      y: 16,
    });
    // Right boundary overflow
    expect(clampFloatingPosition({ x: 5000, y: 300 }, panel, viewport, margin)).toEqual({
      x: 1280 - 320 - 16,
      y: 300,
    });
    // Bottom boundary overflow
    expect(clampFloatingPosition({ x: 400, y: 4000 }, panel, viewport, margin)).toEqual({
      x: 400,
      y: 720 - 48 - 16,
    });
    // Interior passthrough
    expect(clampFloatingPosition({ x: 500, y: 300 }, panel, viewport, margin)).toEqual({
      x: 500,
      y: 300,
    });
    // Viewport smaller than panel + 2*margin stays finite & non-negative
    const tiny = clampFloatingPosition({ x: 999, y: -50 }, { width: 400, height: 80 }, { width: 300, height: 60 }, 12);
    expect(tiny.x).toBe(0);
    expect(tiny.y).toBe(0);
    // NaN / Infinity safety
    const bad = clampFloatingPosition({ x: Number.NaN, y: Number.POSITIVE_INFINITY }, panel, viewport, margin);
    expect(Number.isFinite(bad.x)).toBe(true);
    expect(Number.isFinite(bad.y)).toBe(true);
    expect(bad.x).toBeGreaterThanOrEqual(margin);
    expect(bad.y).toBe(720 - 48 - 16);
  });

  it("releases Space-pan state on tab visibilitychange hidden", () => {
    render(<ViewportHarness requireSpaceToPan />);
    const container = screen.getByTestId("vp-container");
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    expect(container.getAttribute("data-wb-space-pan")).toBe("true");

    Object.defineProperty(document, "hidden", { value: true, configurable: true });
    fireEvent(document, new Event("visibilitychange"));
    expect(container.getAttribute("data-wb-space-pan")).toBe("false");
    Object.defineProperty(document, "hidden", { value: false, configurable: true });
  });
});

describe("v1.4.0 Boost #7A: Warm Paper Controls Pill, Answer Eye & Stationery Micro-components", () => {
  function PaperNotebookHarness() {
    const [zoom, setZoom] = useState(1.25);
    const [centered, setCentered] = useState(0);
    const [answersHidden, setAnswersHidden] = useState(false);
    const [paperSurface, setPaperSurface] = useState<WhiteboardPaperSurface>("warm-parchment");
    const [locked, setLocked] = useState(false);

    return (
      <div
        data-testid="paper-stage"
        data-paper-surface={paperSurface}
        data-answers-hidden={answersHidden ? "true" : "false"}
        data-centered-count={String(centered)}
        className="wb-paper-surface"
      >
        <div className="wb-answer-layer" data-testid="answer-block">
          最终答案：50°
        </div>
        <CollapsibleDerivationDivider
          defaultOpen
          globalAnswersHidden={answersHidden}
        >
          <span>推导步骤：连接圆心 O 与顶点 C。</span>
        </CollapsibleDerivationDivider>
        <WashiPitfallSticky defaultOpen>
          <span>注意区分优弧与劣弧，避免直接套用半角公式。</span>
        </WashiPitfallSticky>
        <WhiteboardCanvasControlsPill
          zoom={zoom}
          onResetZoom={() => setZoom(1)}
          onCenter={() => setCentered((c) => c + 1)}
          answersHidden={answersHidden}
          onToggleAnswersHidden={setAnswersHidden}
          paperSurface={paperSurface}
          onPaperSurfaceChange={setPaperSurface}
          locked={locked}
          onToggleLocked={setLocked}
        />
      </div>
    );
  }

  it("toggles whole-page answer eye, switches all 3 paper surfaces, resets zoom, centers, and toggles stationery cards", () => {
    render(<PaperNotebookHarness />);
    const stage = screen.getByTestId("paper-stage");

    // 1) Zoom reset & center
    const zoomBtn = screen.getByTestId("wb-pill-zoom-reset");
    expect(zoomBtn.textContent).toBe("125%");
    fireEvent.click(zoomBtn);
    expect(zoomBtn.textContent).toBe("100%");

    fireEvent.click(screen.getByTestId("wb-pill-center"));
    expect(stage.getAttribute("data-centered-count")).toBe("1");

    // 2) Whole-page answer-layer eye toggle hides & unveils derivation + stage answer mask
    const eyeBtn = screen.getByTestId("wb-pill-answer-eye");
    expect(eyeBtn.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByTestId("wb-derivation-body")).toBeInTheDocument();

    fireEvent.click(eyeBtn);
    expect(eyeBtn.getAttribute("aria-pressed")).toBe("true");
    expect(stage.getAttribute("data-answers-hidden")).toBe("true");
    expect(screen.queryByTestId("wb-derivation-body")).not.toBeInTheDocument();

    // Local card eye peek still works while page answers are globally hidden
    fireEvent.click(screen.getByTestId("wb-derivation-eye-toggle"));
    expect(screen.getByTestId("wb-derivation-body")).toBeInTheDocument();

    // Unveil whole-page answer layer
    fireEvent.click(eyeBtn);
    expect(eyeBtn.getAttribute("aria-pressed")).toBe("false");
    expect(stage.getAttribute("data-answers-hidden")).toBe("false");

    // 3) Switch across all 3 paper surfaces
    const gridBtn = screen.getByTestId("wb-pill-paper-warm-grid");
    const darkBtn = screen.getByTestId("wb-pill-paper-dark-study-grid");
    const parchmentBtn = screen.getByTestId("wb-pill-paper-warm-parchment");

    expect(parchmentBtn.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(gridBtn);
    expect(stage.getAttribute("data-paper-surface")).toBe("warm-grid");
    expect(gridBtn.getAttribute("aria-checked")).toBe("true");

    fireEvent.click(darkBtn);
    expect(stage.getAttribute("data-paper-surface")).toBe("dark-study-grid");
    expect(darkBtn.getAttribute("aria-checked")).toBe("true");

    fireEvent.click(parchmentBtn);
    expect(stage.getAttribute("data-paper-surface")).toBe("warm-parchment");

    // Radiogroup keyboard ArrowRight / ArrowLeft cycling
    parchmentBtn.focus();
    fireEvent.keyDown(parchmentBtn, { key: "ArrowRight" });
    expect(stage.getAttribute("data-paper-surface")).toBe("warm-grid");
    fireEvent.keyDown(gridBtn, { key: "ArrowLeft" });
    expect(stage.getAttribute("data-paper-surface")).toBe("warm-parchment");

    // 4) Lock toggle
    const lockBtn = screen.getByTestId("wb-pill-lock");
    expect(lockBtn.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(lockBtn);
    expect(lockBtn.getAttribute("aria-pressed")).toBe("true");

    // 5) WashiPitfallSticky collapse/expand
    const stickyToggle = screen.getByTestId("wb-washi-pitfall-toggle");
    expect(stickyToggle.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(stickyToggle);
    expect(stickyToggle.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByTestId("wb-washi-pitfall-body")).not.toBeInTheDocument();
  });

  it("clamps draggable WhiteboardCanvasControlsPill strictly inside viewport bounds", () => {
    Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
    Object.defineProperty(window, "innerHeight", { value: 768, configurable: true });
    render(
      <WhiteboardCanvasControlsPill
        zoom={1}
        onResetZoom={vi.fn()}
        onCenter={vi.fn()}
        answersHidden={false}
        onToggleAnswersHidden={vi.fn()}
        paperSurface="warm-parchment"
        onPaperSurfaceChange={vi.fn()}
        locked={false}
        onToggleLocked={vi.fn()}
        draggable
        viewportMargin={12}
      />,
    );
    const pill = screen.getByTestId("wb-canvas-controls-pill");
    vi.spyOn(pill, "getBoundingClientRect").mockReturnValue({
      left: 500,
      top: 500,
      right: 820,
      bottom: 544,
      width: 320,
      height: 44,
      x: 500,
      y: 500,
      toJSON: () => ({}),
    });
    const handle = screen.getByTestId("wb-pill-drag-handle");
    fireEvent.pointerDown(handle, { pointerId: 1, clientX: 520, clientY: 520 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 9999, clientY: 9999 });
    expect(pill.style.left).toBe(`${1024 - 320 - 12}px`);
    expect(pill.style.top).toBe(`${768 - 44 - 12}px`);

    fireEvent.pointerMove(handle, { pointerId: 1, clientX: -9999, clientY: -9999 });
    expect(pill.style.left).toBe("12px");
    expect(pill.style.top).toBe("12px");
    fireEvent.pointerUp(handle, { pointerId: 1, clientX: -9999, clientY: -9999 });
  });
});

describe("v1.4.0 Boost #7A: MotionKaraokeRenderer & prefers-reduced-motion", () => {
  it("synchronizes formula warm-gold highlight, SVG stroke-dashoffset, camera push/pull, and kit params with currentMs", () => {
    const frame = makeSampleMotionFrame();
    const onFormulaChange = vi.fn();
    const onKitParamsChange = vi.fn();

    const { rerender } = render(
      <MotionKaraokeRenderer
        frame={frame}
        currentMs={500}
        reducedMotion={false}
        onActiveFormulaTokenChange={onFormulaChange}
        onKitParamsChange={onKitParamsChange}
      />,
    );

    // At 500ms: stroke arc_circle is half drawn (377 * 0.5 = 188.5), word 0 active
    const svgHost = screen.getByTestId("wb-karaoke-svg-host");
    const arcEl = svgHost.querySelector('[data-stroke-id="arc_circle"]');
    expect(arcEl).not.toBeNull();
    expect(Number(arcEl?.getAttribute("stroke-dashoffset"))).toBeCloseTo(188.5, 1);
    expect(screen.getByTestId("wb-karaoke-word-0").getAttribute("data-active")).toBe("true");
    expect(screen.getByTestId("wb-karaoke-formula-sym_alpha").getAttribute("data-formula-active")).toBe("false");

    // Advance to 1200ms: sym_alpha formula token highlights in warm gold, arc_circle complete (offset 0)
    rerender(
      <MotionKaraokeRenderer
        frame={frame}
        currentMs={1200}
        reducedMotion={false}
        onActiveFormulaTokenChange={onFormulaChange}
        onKitParamsChange={onKitParamsChange}
      />,
    );
    expect(screen.getByTestId("wb-karaoke-formula-sym_alpha").getAttribute("data-formula-active")).toBe("true");
    expect(screen.getByTestId("wb-karaoke-formula-sym_theta").getAttribute("data-formula-active")).toBe("false");
    expect(Number(svgHost.querySelector('[data-stroke-id="arc_circle"]')?.getAttribute("stroke-dashoffset"))).toBe(0);
    expect(onFormulaChange).toHaveBeenLastCalledWith("sym_alpha");

    // Camera zoom interpolated midway between 0ms (1.0) and 2000ms (1.2) -> 1.12
    const stage = screen.getByTestId("wb-karaoke-camera-stage");
    expect(stage.style.transform).toContain("scale(1.12)");

    // Advance to 3200ms: sym_theta highlights, kit param theta interpolated (20 -> 140 at 80% = 116)
    rerender(
      <MotionKaraokeRenderer
        frame={frame}
        currentMs={3200}
        reducedMotion={false}
        onActiveFormulaTokenChange={onFormulaChange}
        onKitParamsChange={onKitParamsChange}
      />,
    );
    expect(screen.getByTestId("wb-karaoke-formula-sym_theta").getAttribute("data-formula-active")).toBe("true");
    expect(onKitParamsChange).toHaveBeenLastCalledWith({ circle_arc_01: { theta: 116 } });

    // Pure helpers check
    const strokeHalf = computeStrokeRevealState(frame.svg_stroke_reveals[0], 500, false);
    expect(strokeHalf.progress).toBeCloseTo(0.5, 2);
    const camMid = interpolateCameraState(frame.camera_keyframes, 1000, false);
    expect(camMid.zoom).toBeCloseTo(1.1, 2);
    const kitMid = evaluateKitParamInterpolations(frame.kit_param_interpolations, 2000, false);
    expect(kitMid.circle_arc_01.theta).toBe(80);
  });

  it("strictly respects prefers-reduced-motion media query with instant non-flickering presentation", () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockImplementation((query: string) => ({
        matches: query.includes("prefers-reduced-motion: reduce"),
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    );

    const frame = makeSampleMotionFrame();
    render(<MotionKaraokeRenderer frame={frame} currentMs={1200} />);

    const root = screen.getByTestId("wb-motion-karaoke-renderer");
    const stage = screen.getByTestId("wb-karaoke-camera-stage");
    const svgHost = screen.getByTestId("wb-karaoke-svg-host");

    expect(root.getAttribute("data-reduced-motion")).toBe("true");
    expect(stage.style.transform).toBe("translate3d(0px, 0px, 0) scale(1)");
    // All strokes immediately complete (offset 0, zero drawing animation)
    expect(svgHost.querySelector('[data-stroke-id="arc_circle"]')?.getAttribute("stroke-dashoffset")).toBe("0");
    expect(svgHost.querySelector('[data-stroke-id="radius_vec"]')?.getAttribute("stroke-dashoffset")).toBe("0");
    // Static formula highlight still works for instructional clarity
    expect(screen.getByTestId("wb-karaoke-formula-sym_alpha").getAttribute("data-formula-active")).toBe("true");
    expect(screen.getByTestId("wb-karaoke-reduced-motion-note")).toBeInTheDocument();
  });

  it("handles inline callbacks without redundant firing, duplicate-timestamp keyframes, and positional *_stroke_N fallback", () => {
    const formulaCalls: Array<string | null> = [];
    const kitCalls: Array<Record<string, Record<string, number>>> = [];
    const frame = makeSampleMotionFrame();
    // SVG shapes without explicit IDs matched via *_stroke_N positional fallback
    frame.blocks[1] = {
      id: "b_svg",
      kind: "diagram_svg",
      caption: "无标识图",
      downloadable: true,
      svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"><path d="M 10 10 L 180 90" stroke="#000" fill="none"/></svg>',
    };
    frame.svg_stroke_reveals = [
      { element_id: "b_svg_stroke_1", start_ms: 0, duration_ms: 1000, path_length_hint: 200, easing: "linear" },
    ];
    frame.camera_keyframes = [
      { at_ms: 0, focus_block_id: "a", zoom: 1.0, tx: 0, ty: 0, easing: "linear" },
      { at_ms: 0, focus_block_id: "b", zoom: 1.25, tx: 10, ty: -5, easing: "linear" },
    ];

    const { rerender } = render(
      <MotionKaraokeRenderer
        frame={frame}
        currentMs={500}
        reducedMotion={false}
        onActiveFormulaTokenChange={(id) => formulaCalls.push(id)}
        onKitParamsChange={(p) => kitCalls.push(p)}
      />,
    );
    // Re-render at same currentMs with fresh inline callback references -> must NOT double-fire
    rerender(
      <MotionKaraokeRenderer
        frame={frame}
        currentMs={500}
        reducedMotion={false}
        onActiveFormulaTokenChange={(id) => formulaCalls.push(id)}
        onKitParamsChange={(p) => kitCalls.push(p)}
      />,
    );
    expect(formulaCalls).toHaveLength(1);
    expect(kitCalls).toHaveLength(1);

    const svgHost = screen.getByTestId("wb-karaoke-svg-host");
    const pathEl = svgHost.querySelector("path");
    expect(pathEl?.getAttribute("data-stroke-id")).toBe("b_svg_stroke_1");
    expect(Number(pathEl?.getAttribute("stroke-dashoffset"))).toBeCloseTo(100, 1);

    const camCut = interpolateCameraState(frame.camera_keyframes, 0, false);
    expect(camCut.zoom).toBe(1.25);
    const camDup = interpolateCameraState(
      [
        { at_ms: 500, focus_block_id: "a", zoom: 1.0, tx: 0, ty: 0, easing: "linear" },
        { at_ms: 500, focus_block_id: "b", zoom: 1.3, tx: 12, ty: 4, easing: "linear" },
        { at_ms: 1000, focus_block_id: "c", zoom: 1.0, tx: 0, ty: 0, easing: "linear" },
      ],
      500,
      false,
    );
    expect(camDup.zoom).toBe(1.3);
  });

  it("evaluates multi-segment kit interpolations without clobbering earlier segments and skips <defs> markers in positional stroke fallback", () => {
    const multiSegs = [
      { kit_id: "k1", param_name: "theta", from_value: 0, to_value: 100, start_ms: 0, end_ms: 1000, easing: "linear" as const },
      { kit_id: "k1", param_name: "theta", from_value: 100, to_value: 200, start_ms: 1000, end_ms: 2000, easing: "linear" as const },
    ];
    expect(evaluateKitParamInterpolations(multiSegs, 500, false).k1.theta).toBe(50);
    expect(evaluateKitParamInterpolations(multiSegs, 1500, false).k1.theta).toBe(150);
    expect(evaluateKitParamInterpolations(multiSegs, 500, true).k1.theta).toBe(200);

    // SVG with <defs><marker><path/></marker></defs> followed by visible <path>
    const svgWithMarker =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">' +
      '<defs><marker id="arr"><path d="M 0 0 L 6 3 L 0 6 Z" /></marker></defs>' +
      '<path d="M 10 50 L 180 50" stroke="#a84b18" fill="none" />' +
      "</svg>";
    const { rerender } = render(
      <MotionKaraokeRenderer
        currentMs={500}
        reducedMotion={false}
        svgMarkup={svgWithMarker}
        svgStrokeReveals={[
          { element_id: "svg_marker_stroke_1", start_ms: 0, duration_ms: 1000, path_length_hint: 200, easing: "linear" },
        ]}
      />,
    );
    const svgHost = screen.getByTestId("wb-karaoke-svg-host");
    const markerPath = svgHost.querySelector("defs marker path");
    const visiblePath = svgHost.querySelector("svg > path");
    expect(markerPath?.getAttribute("data-stroke-id")).toBeNull();
    expect(visiblePath?.getAttribute("data-stroke-id")).toBe("svg_marker_stroke_1");
    expect(Number(visiblePath?.getAttribute("stroke-dashoffset"))).toBeCloseTo(100, 1);

    // Switching to empty reveals cleans up previously applied stroke attributes
    rerender(
      <MotionKaraokeRenderer
        currentMs={500}
        reducedMotion={false}
        svgMarkup={svgWithMarker}
        svgStrokeReveals={[]}
      />,
    );
    expect(visiblePath?.getAttribute("data-stroke-id")).toBeNull();
  });
});

describe("v1.4.0 Boost #7A: Offline Interactive HTML & Zero-FFmpeg WebCodecs MP4 Exporter", () => {
  it("builds sanitized zero-CDN self-contained offline interactive HTML", () => {
    const deck = makeSampleMotionDeck();
    deck.frames[0].blocks.push({
      id: "b_tainted",
      kind: "board_markdown",
      markdown:
        "External https://cdn.jsdelivr.net/npm/x.js loopback http://127.0.0.1:8001/health path C:\\Users\\admin\\a.pdf <script>alert(1)</script>",
    });

    const html = buildOfflineInteractiveHtml(deck, {
      paperSurface: "warm-grid",
      includeAnswerMask: true,
      language: "zh",
    });

    expect(html).toContain("<!DOCTYPE html>");
    expect(html).toContain("Content-Security-Policy");
    expect(html).toContain("default-src 'none'");
    expect(html).toContain('data-paper="warm-grid"');
    expect(html).toContain('id="btn-eye"');
    expect(html).toContain('id="btn-prev"');
    expect(html).toContain('id="btn-next"');
    expect(html).not.toContain("cdn.jsdelivr.net");
    expect(html).not.toContain("127.0.0.1");
    expect(html).not.toContain("C:\\Users\\admin");
    expect(html).not.toContain("<script>alert(1)");
    // Preserves canonical SVG XML namespace so diagrams render visibly in browsers
    expect(html).toContain("http://www.w3.org/2000/svg");

    // Scrubs slash-delimited SVG event handlers, SMIL <animate>, protocol-relative CDN, ws://, file://
    const xssDeck = makeSampleMotionDeck();
    xssDeck.frames[0].blocks.push(
      {
        id: "b_svg_xss",
        kind: "diagram_svg",
        caption: "xss svg",
        downloadable: true,
        svg: '<svg/onload="alert(1)" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><animate attributeName="href" to="javascript:alert(2)"/><circle cx="50" cy="50" r="20"/></svg>',
      },
      {
        id: "b_proto_leak",
        kind: "board_markdown",
        markdown: "CDN //cdn.evil.test/x.js socket ws://evil.test/s file://host/secret.txt",
      },
    );
    const xssHtml = buildOfflineInteractiveHtml(xssDeck);
    expect(xssHtml).not.toContain("onload=");
    expect(xssHtml).not.toContain("javascript:");
    expect(xssHtml).not.toContain("<animate");
    expect(xssHtml).not.toContain("//cdn.evil.test");
    expect(xssHtml).not.toContain("ws://evil.test");
    expect(xssHtml).not.toContain("file://host/secret");

    // Preserves canonical xmlns:xlink without emitting illegal XML 1.0 `xmlns:prefix=""`
    // and strips non-W3C xmlns:* declarations plus prefixed nodes/attributes cleanly.
    const nsDeck = makeSampleMotionDeck();
    nsDeck.frames[0].blocks[1] = {
      id: "b_svg",
      kind: "diagram_svg",
      caption: "Namespace SVG",
      downloadable: true,
      svg:
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" ' +
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" ' +
        'xmlns:evil="https://cdn.evil.test/ns" inkscape:version="1.3" viewBox="0 0 200 100">' +
        '<defs><linearGradient id="g1"><stop offset="0%" stop-color="#a84b18"/></linearGradient>' +
        '<linearGradient id="g2" xlink:href="#g1"/></defs>' +
        "<evil:payload>steal</evil:payload>" +
        '<a xlink:href="javascript:alert(1)"><circle id="arc_circle" cx="60" cy="50" r="30" fill="url(#g2)"/></a>' +
        "</svg>",
    };
    const nsHtml = buildOfflineInteractiveHtml(nsDeck);
    const jsonMatch = nsHtml.match(
      /<script type="application\/json" id="lucern-offline-scene">([\s\S]*?)<\/script>/,
    );
    expect(jsonMatch).not.toBeNull();
    const parsedScene = JSON.parse(jsonMatch![1]) as {
      frames: Array<{ blocks: Array<{ svg?: string }> }>;
    };
    const sanitizedSvg = parsedScene.frames[0].blocks[1].svg ?? "";
    expect(sanitizedSvg).toContain('xmlns="http://www.w3.org/2000/svg"');
    expect(sanitizedSvg).toContain('xmlns:xlink="http://www.w3.org/1999/xlink"');
    expect(sanitizedSvg).toContain('xlink:href="#g1"');
    expect(sanitizedSvg).not.toMatch(/xmlns:[A-Za-z_][\w.-]*\s*=\s*["']\s*["']/);
    expect(sanitizedSvg).not.toContain("inkscape");
    expect(sanitizedSvg).not.toContain("cdn.evil.test");
    expect(sanitizedSvg).not.toContain("evil:payload");
    expect(sanitizedSvg).not.toContain("javascript:");
    const parsedDoc = new DOMParser().parseFromString(sanitizedSvg, "image/svg+xml");
    expect(parsedDoc.documentElement.nodeName.toLowerCase()).toBe("svg");
    expect(parsedDoc.querySelector("parsererror")).toBeNull();
    expect(parsedDoc.querySelector("#arc_circle")).not.toBeNull();

    // Preserves SVG text containing `one=1 and href=2`, <clipPath>, valid LaTeX `$f:\mathbb{R}\to\mathbb{R}$`,
    // and exports kit_param_interpolations for live offline scrubbing
    const mathAndTextDeck = makeSampleMotionDeck();
    mathAndTextDeck.frames[0].blocks.push({
      id: "b_latex_colon",
      kind: "board_markdown",
      markdown: "设 $f:\\mathbb{R}\\to\\mathbb{R}$ 且 $x:\\frac{1}{2}$ 并清除 D:\\secret.txt 与 C:\\Users",
    });
    mathAndTextDeck.frames[0].blocks[1] = {
      id: "b_svg",
      kind: "diagram_svg",
      caption: "Text & ClipPath SVG",
      downloadable: true,
      svg:
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 240 120">' +
        '<defs><linearGradient id="g1"><stop offset="0%" stop-color="#a84b18"/></linearGradient>' +
        '<linearGradient id="g2" xlink:href="#g1"/>' +
        '<clipPath id="cp1"><rect x="0" y="0" width="240" height="120"/></clipPath></defs>' +
        '<rect x="10" y="10" width="100" height="60" fill="url(#g2)" clip-path="url(#cp1)"/>' +
        '<text x="20" y="95">one=1 and href=2</text>' +
        "</svg>",
    };
    const mathHtml = buildOfflineInteractiveHtml(mathAndTextDeck);
    const mathJsonMatch = mathHtml.match(
      /<script type="application\/json" id="lucern-offline-scene">([\s\S]*?)<\/script>/,
    );
    expect(mathJsonMatch).not.toBeNull();
    const mathScene = JSON.parse(mathJsonMatch![1]) as {
      frames: Array<{
        blocks: Array<{ markdown?: string; svg?: string }>;
        kit_param_interpolations: Array<{ param_name: string }>;
      }>;
    };
    const mdStr = mathScene.frames[0].blocks[3].markdown ?? "";
    expect(mdStr).toContain("$f:\\mathbb{R}\\to\\mathbb{R}$");
    expect(mdStr).toContain("$x:\\frac{1}{2}$");
    expect(mdStr).not.toContain("D:\\secret.txt");
    expect(mdStr).not.toContain("C:\\Users");

    const textSvg = mathScene.frames[0].blocks[1].svg ?? "";
    expect(textSvg).toContain("one=1 and href=2");
    expect(textSvg).toContain("<clipPath");
    expect(textSvg).toContain('clip-path="url(#cp1)"');
    const textDoc = new DOMParser().parseFromString(textSvg, "image/svg+xml");
    expect(textDoc.querySelector("parsererror")).toBeNull();
    expect(textDoc.querySelector("text")?.textContent).toBe("one=1 and href=2");
    expect(mathScene.frames[0].kit_param_interpolations).toHaveLength(1);
    expect(mathScene.frames[0].kit_param_interpolations[0].param_name).toBe("theta");
  });

  it("gracefully degrades exportLectureToMp4 without throwing when WebCodecs is unavailable", async () => {
    const deck = makeSampleMotionDeck();
    const progressLog: number[] = [];

    const result = await exportLectureToMp4(deck, {
      fps: 10,
      onProgress: (p) => progressLog.push(p.progress),
    });

    expect(result.ok).toBe(true);
    expect(result.aborted).toBe(false);
    expect(result.degraded).toBe(true);
    expect(result.mode).toBe("offline_html_fallback");
    expect(result.mimeType).toContain("text/html");
    expect(result.filename.endsWith(".html")).toBe(true);
    expect(result.blob).not.toBeNull();
    expect(result.html).toContain("<!DOCTYPE html>");
    expect(progressLog[progressLog.length - 1]).toBe(1);
    for (let i = 1; i < progressLog.length; i += 1) {
      expect(progressLog[i]).toBeGreaterThanOrEqual(progressLog[i - 1]);
    }
  });

  it("produces valid ISO-BMFF MP4 bytes with ftyp/mdat/moov/avc1/avcC when WebCodecs VideoEncoder is available", async () => {
    // Mock OffscreenCanvas 2D context + WebCodecs VideoEncoder & VideoFrame
    const fakeCtx = {
      save: vi.fn(),
      restore: vi.fn(),
      fillRect: vi.fn(),
      strokeRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      stroke: vi.fn(),
      fillText: vi.fn(),
      fillStyle: "",
      strokeStyle: "",
      lineWidth: 1,
      globalAlpha: 1,
      font: "",
    };
    class MockOffscreenCanvas {
      width: number;
      height: number;
      constructor(w: number, h: number) {
        this.width = w;
        this.height = h;
      }
      getContext() {
        return fakeCtx;
      }
    }
    class MockVideoFrame {
      timestamp: number;
      duration: number;
      closed = false;
      constructor(_source: unknown, init: { timestamp: number; duration: number }) {
        this.timestamp = init.timestamp;
        this.duration = init.duration;
      }
      close() {
        this.closed = true;
      }
    }
    class MockVideoEncoder {
      static async isConfigSupported() {
        return { supported: true };
      }
      private outputCb: (chunk: unknown, meta?: unknown) => void;
      private pendingChunks: Array<{ key: boolean; duration: number }> = [];
      constructor(init: { output: (chunk: unknown, meta?: unknown) => void }) {
        this.outputCb = init.output;
      }
      configure() {
        /* ok */
      }
      encode(frame: MockVideoFrame, opts?: { keyFrame?: boolean }) {
        this.pendingChunks.push({
          key: Boolean(opts?.keyFrame),
          duration: frame.duration,
        });
      }
      async flush() {
        const avccDesc = new Uint8Array([1, 0x64, 0x00, 0x28, 0xff, 0xe1, 0x00, 0x04, 0x67, 0x64, 0x00, 0x28]);
        this.pendingChunks.forEach((entry, idx) => {
          const nalPayload = new Uint8Array([0x00, 0x00, 0x00, 0x04, 0x65, 0x88, 0x84, idx & 0xff]);
          this.outputCb(
            {
              type: entry.key ? "key" : "delta",
              duration: entry.duration,
              byteLength: nalPayload.byteLength,
              copyTo: (dst: Uint8Array) => dst.set(nalPayload),
            },
            idx === 0 ? { decoderConfig: { description: avccDesc } } : undefined,
          );
        });
      }
      close() {
        /* ok */
      }
    }

    vi.stubGlobal("OffscreenCanvas", MockOffscreenCanvas);
    vi.stubGlobal("VideoFrame", MockVideoFrame);
    vi.stubGlobal("VideoEncoder", MockVideoEncoder);

    const deck = makeSampleMotionDeck();
    deck.frames[0].duration_ms = 300;
    const result = await exportLectureToMp4(deck, {
      width: 1920,
      height: 1080,
      fps: 10,
      paperSurface: "warm-parchment",
    });

    expect(result.ok).toBe(true);
    expect(result.degraded).toBe(false);
    expect(result.mode).toBe("webcodecs_mp4");
    expect(result.mimeType).toBe("video/mp4");
    expect(result.filename.endsWith(".mp4")).toBe(true);
    expect(result.width).toBe(1920);
    expect(result.height).toBe(1080);
    expect(result.totalVideoFrames).toBe(3);
    expect(result.bytes).not.toBeNull();

    const ascii = new TextDecoder("latin1").decode(result.bytes!);
    expect(ascii.slice(4, 8)).toBe("ftyp");
    expect(ascii).toContain("isom");
    expect(ascii).toContain("mdat");
    expect(ascii).toContain("moov");
    expect(ascii).toContain("avc1");
    expect(ascii).toContain("avcC");

    // Verify IsoBmffAvcMp4Muxer standalone finalize produces valid box sizes
    const muxer = new IsoBmffAvcMp4Muxer(1920, 1080);
    muxer.addSample(new Uint8Array([0, 0, 0, 2, 0x65, 0x01]), 33333, true);
    const standaloneBytes = muxer.finalize();
    const view = new DataView(standaloneBytes.buffer);
    const ftypSize = view.getUint32(0, false);
    expect(ftypSize).toBeGreaterThanOrEqual(24);
    expect(new TextDecoder("latin1").decode(standaloneBytes.slice(ftypSize + 4, ftypSize + 8))).toBe("mdat");
  });

  it("cancels exportLectureToMp4 gracefully when AbortSignal is triggered", async () => {
    const controller = new AbortController();
    controller.abort();
    const result = await exportLectureToMp4(makeSampleMotionDeck(), {
      signal: controller.signal,
    });
    expect(result.ok).toBe(false);
    expect(result.aborted).toBe(true);
    expect(result.mode).toBe("aborted");
  });

  it("supports v1 WhiteboardLessonDeck directly in buildOfflineInteractiveHtml and exportLectureToMp4", async () => {
    const v1Deck = {
      schema_version: 1 as const,
      deck_id: "deck_v1_compat",
      path_id: "path_v1",
      kp_id: "h_math.v1",
      source_mode: "offline_compiled" as const,
      total_frames: 1,
      estimated_minutes: 1.5,
      frames: [
        {
          frame_id: "v1_f1",
          frame_index: 1,
          lesson_phase: "p1_hook" as const,
          keypoint_zh: "向后兼容测试幕",
          blocks: [
            { id: "v1_b1", kind: "board_markdown" as const, markdown: "函数导数定义 $f'(x)$。" },
          ],
          narration: {
            tts_fallback_mode: "silent_timer" as const,
            spoken_narration_zh: "观察导数定义。",
            duration_ms: 1500,
            captions: [],
          },
        },
      ],
    };

    const html = buildOfflineInteractiveHtml(v1Deck, { language: "en" });
    expect(html).toContain('<html lang="en">');
    expect(html).toContain("Hide Answers");

    const res = await exportLectureToMp4(v1Deck);
    expect(res.ok).toBe(true);
    expect(res.mode).toBe("offline_html_fallback");
  });

  it("handles mid-flush AbortSignal, enforces even H.264 dimensions + realtime latency, and reaches Tier-2 MediaRecorder even when OffscreenCanvas exists", async () => {
    const fakeCtx = {
      save: vi.fn(),
      restore: vi.fn(),
      fillRect: vi.fn(),
      strokeRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      stroke: vi.fn(),
      fillText: vi.fn(),
      fillStyle: "",
      strokeStyle: "",
      lineWidth: 1,
      globalAlpha: 1,
      font: "",
    };
    class MockOffscreenCanvas {
      width: number;
      height: number;
      constructor(w: number, h: number) {
        this.width = w;
        this.height = h;
      }
      getContext() {
        return fakeCtx;
      }
    }
    class MockVideoFrame {
      timestamp: number;
      duration: number;
      constructor(_s: unknown, init: { timestamp: number; duration: number }) {
        this.timestamp = init.timestamp;
        this.duration = init.duration;
      }
      close() {}
    }

    // 1) Mid-flush AbortSignal cancels cleanly and configures even dimensions + realtime latencyMode
    let configuredCfg: VideoEncoderConfig | null = null;
    const controller = new AbortController();
    class AbortDuringFlushEncoder {
      static async isConfigSupported() {
        return { supported: true };
      }
      closed = false;
      configure(cfg: VideoEncoderConfig) {
        configuredCfg = cfg;
      }
      encode() {}
      async flush() {
        controller.abort();
      }
      close() {
        this.closed = true;
      }
    }
    vi.stubGlobal("OffscreenCanvas", MockOffscreenCanvas);
    vi.stubGlobal("VideoFrame", MockVideoFrame);
    vi.stubGlobal("VideoEncoder", AbortDuringFlushEncoder);

    const deck = makeSampleMotionDeck();
    deck.frames[0].duration_ms = 200;
    const abortedRes = await exportLectureToMp4(deck, {
      width: 1281,
      height: 721,
      fps: 10,
      signal: controller.signal,
    });
    expect(abortedRes.aborted).toBe(true);
    expect(abortedRes.ok).toBe(false);
    expect(configuredCfg).not.toBeNull();
    expect(configuredCfg!.width).toBe(1280);
    expect(configuredCfg!.height).toBe(720);
    expect(configuredCfg!.latencyMode).toBe("realtime");
    expect(configuredCfg!.codec).toBe("avc1.42E028");

    // 2) Tier-2 MediaRecorder WebM fallback works even when OffscreenCanvas exists, and stops tracks
    vi.unstubAllGlobals();
    vi.stubGlobal("OffscreenCanvas", MockOffscreenCanvas);
    const trackStop = vi.fn();
    const requestFrame = vi.fn();
    const fakeStream = {
      getTracks: () => [{ stop: trackStop }],
      getVideoTracks: () => [{ stop: trackStop, requestFrame }],
    } as unknown as MediaStream;
    const origCreateElement = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation(((tagName: string) => {
      const el = origCreateElement(tagName);
      if (tagName.toLowerCase() === "canvas") {
        (el as HTMLCanvasElement).getContext = vi.fn(() => fakeCtx) as unknown as HTMLCanvasElement["getContext"];
        (el as HTMLCanvasElement).captureStream = vi.fn(() => fakeStream);
      }
      return el;
    }) as typeof document.createElement);

    class MockMediaRecorder {
      static isTypeSupported(mime: string) {
        return mime === "video/webm;codecs=vp9";
      }
      state: "inactive" | "recording" = "inactive";
      private listeners = new Map<string, Array<(ev: unknown) => void>>();
      addEventListener(type: string, cb: (ev: unknown) => void) {
        const list = this.listeners.get(type) ?? [];
        list.push(cb);
        this.listeners.set(type, list);
      }
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        const dataBlob = new Blob([new Uint8Array([0x1a, 0x45, 0xdf, 0xa3])], { type: "video/webm" });
        for (const cb of this.listeners.get("dataavailable") ?? []) {
          cb({ data: dataBlob });
        }
        for (const cb of this.listeners.get("stop") ?? []) {
          cb({});
        }
      }
    }
    vi.stubGlobal("MediaRecorder", MockMediaRecorder);

    const tier2Res = await exportLectureToMp4(deck, { width: 1280, height: 720, fps: 10 });
    expect(tier2Res.ok).toBe(true);
    expect(tier2Res.degraded).toBe(true);
    expect(tier2Res.mode).toBe("mediarecorder_webm");
    expect(tier2Res.mimeType).toBe("video/webm");
    expect(tier2Res.filename.endsWith(".webm")).toBe(true);
    expect(tier2Res.bytes && tier2Res.bytes.byteLength).toBeGreaterThan(0);
    expect(trackStop).toHaveBeenCalledTimes(1);
    expect(requestFrame).toHaveBeenCalled();
  });

  it("does not hang when Tier-2 MediaRecorder emits error without stop, and renders interpolated kit_lab params per localMs", async () => {
    const fillTextCalls: string[] = [];
    const fakeCtx = {
      save: vi.fn(),
      restore: vi.fn(),
      fillRect: vi.fn(),
      strokeRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      stroke: vi.fn(),
      fillText: vi.fn((text: string) => {
        fillTextCalls.push(text);
      }),
      fillStyle: "",
      strokeStyle: "",
      lineWidth: 1,
      globalAlpha: 1,
      font: "",
    };
    class MockOffscreenCanvas {
      width: number;
      height: number;
      constructor(w: number, h: number) {
        this.width = w;
        this.height = h;
      }
      getContext() {
        return fakeCtx;
      }
    }

    // 1) Tier-2 MediaRecorder fires "error" WITHOUT firing "stop" -> must settle & fall back to Tier 3 HTML
    vi.stubGlobal("OffscreenCanvas", MockOffscreenCanvas);
    const trackStop = vi.fn();
    const requestFrame = vi.fn();
    const fakeStream = {
      getTracks: () => [{ stop: trackStop }],
      getVideoTracks: () => [{ stop: trackStop, requestFrame }],
    } as unknown as MediaStream;
    const origCreateElement = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation(((tagName: string) => {
      const el = origCreateElement(tagName);
      if (tagName.toLowerCase() === "canvas") {
        (el as HTMLCanvasElement).getContext = vi.fn(() => fakeCtx) as unknown as HTMLCanvasElement["getContext"];
        (el as HTMLCanvasElement).captureStream = vi.fn(() => fakeStream);
      }
      return el;
    }) as typeof document.createElement);

    class ErrorOnlyMediaRecorder {
      static isTypeSupported() {
        return true;
      }
      state: "inactive" | "recording" = "inactive";
      private listeners = new Map<string, Array<(ev: unknown) => void>>();
      addEventListener(type: string, cb: (ev: unknown) => void) {
        const list = this.listeners.get(type) ?? [];
        list.push(cb);
        this.listeners.set(type, list);
      }
      removeEventListener(type: string, cb: (ev: unknown) => void) {
        const list = this.listeners.get(type) ?? [];
        this.listeners.set(type, list.filter((fn) => fn !== cb));
      }
      start() {
        this.state = "recording";
      }
      stop() {
        // Simulate browser MediaRecorder firing error without ever firing stop
        setTimeout(() => {
          this.state = "inactive";
          for (const cb of this.listeners.get("error") ?? []) {
            cb({ error: new Error("encoder crash") });
          }
        }, 5);
      }
    }
    vi.stubGlobal("MediaRecorder", ErrorOnlyMediaRecorder);

    const deck = makeSampleMotionDeck();
    const fallbackRes = await exportLectureToMp4(deck, { width: 1280, height: 720, fps: 10 });
    expect(fallbackRes.ok).toBe(true);
    expect(fallbackRes.degraded).toBe(true);
    expect(fallbackRes.mode).toBe("offline_html_fallback");
    expect(trackStop).toHaveBeenCalledTimes(1);

    // 2) WebCodecs MP4 render reflects interpolated kit_param_interpolations across localMs
    vi.unstubAllGlobals();
    fillTextCalls.length = 0;

    class MockVideoFrame {
      timestamp: number;
      duration: number;
      constructor(_s: unknown, init: { timestamp: number; duration: number }) {
        this.timestamp = init.timestamp;
        this.duration = init.duration;
      }
      close() {}
    }
    class MockVideoEncoder {
      static async isConfigSupported() {
        return { supported: true };
      }
      private outputCb: (chunk: unknown, meta?: unknown) => void;
      private pending: number[] = [];
      constructor(init: { output: (chunk: unknown, meta?: unknown) => void }) {
        this.outputCb = init.output;
      }
      configure(_cfg?: VideoEncoderConfig) {
        void _cfg;
      }
      encode(frame: MockVideoFrame) {
        this.pending.push(frame.duration);
      }
      async flush() {
        const avcc = new Uint8Array([1, 0x42, 0xe0, 0x28, 0xff, 0xe1, 0x00, 0x04, 0x67, 0x42, 0xe0, 0x28]);
        this.pending.forEach((dur, idx) => {
          const nal = new Uint8Array([0, 0, 0, 2, 0x65, idx & 0xff]);
          this.outputCb(
            {
              type: idx === 0 ? "key" : "delta",
              duration: dur,
              byteLength: nal.byteLength,
              copyTo: (dst: Uint8Array) => dst.set(nal),
            },
            idx === 0 ? { decoderConfig: { description: avcc } } : undefined,
          );
        });
      }
      close() {}
    }
    vi.stubGlobal("OffscreenCanvas", MockOffscreenCanvas);
    vi.stubGlobal("VideoFrame", MockVideoFrame);
    vi.stubGlobal("VideoEncoder", MockVideoEncoder);

    const kitDeck = makeSampleMotionDeck();
    kitDeck.frames[0].duration_ms = 200;
    kitDeck.frames[0].blocks = [
      {
        id: "k_lab",
        kind: "kit_lab",
        template_id: "circle_arc_explorer",
        scene_id: "circle_arc_01",
        title: "动点 C 圆弧实验",
        params: { theta: 30, radius: 5 },
      },
    ];
    kitDeck.frames[0].kit_param_interpolations = [
      {
        kit_id: "circle_arc_01",
        param_name: "theta",
        from_value: 20,
        to_value: 120,
        start_ms: 0,
        end_ms: 200,
        easing: "linear",
        block_id: "k_lab",
      },
    ];
    const mp4Res = await exportLectureToMp4(kitDeck, {
      width: 1280,
      height: 720,
      fps: 10,
    });
    expect(mp4Res.ok).toBe(true);
    expect(mp4Res.mode).toBe("webcodecs_mp4");
    // At fps=10 over 200ms -> 2 frames: localMs=0 (theta=20) and localMs=100 (theta=70), never static theta=30
    const paramLines = fillTextCalls.filter((t) => t.includes("theta="));
    expect(paramLines.some((t) => t.includes("theta=20"))).toBe(true);
    expect(paramLines.some((t) => t.includes("theta=70"))).toBe(true);
    expect(paramLines.some((t) => t.includes("theta=30"))).toBe(false);
    expect(paramLines.every((t) => t.includes("radius=5"))).toBe(true);

    // 3) 60fps 1080p promotes Level 4.2 codec (`avc1.42E02A`) and exact word boundary localMs=100 picks WORD_B (not WORD_A)
    let seenCodec60 = "";
    class CodecCaptureEncoder extends MockVideoEncoder {
      override configure(cfg?: VideoEncoderConfig) {
        seenCodec60 = cfg?.codec ?? "";
      }
    }
    vi.stubGlobal("VideoEncoder", CodecCaptureEncoder);
    const boundaryDeck = makeSampleMotionDeck();
    boundaryDeck.frames[0].duration_ms = 200;
    boundaryDeck.frames[0].word_timings = [
      { word: "WORD_A", start_ms: 0, end_ms: 100, formula_token_id: null },
      { word: "WORD_B", start_ms: 100, end_ms: 200, formula_token_id: null },
    ];
    const mp460 = await exportLectureToMp4(boundaryDeck, { width: 1920, height: 1080, fps: 60 });
    expect(mp460.ok).toBe(true);
    expect(seenCodec60).toBe("avc1.42E02A");

    fillTextCalls.length = 0;
    const mp4Boundary = await exportLectureToMp4(boundaryDeck, { width: 1280, height: 720, fps: 10 });
    expect(mp4Boundary.ok).toBe(true);
    // At fps=10 over 200ms -> 2 frames: localMs=0 (WORD_A) and localMs=100 (exact boundary -> WORD_B)
    const renderedWords = fillTextCalls.filter((t) => t === "WORD_A" || t === "WORD_B");
    expect(renderedWords).toEqual(["WORD_A", "WORD_B"]);
  });
});
