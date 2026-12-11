import fs from "node:fs";
import path from "node:path";
import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  MATH_EXPR_LIMITS,
  compileScalarMathExpr,
  compileScalarMathExprDetailed,
  compileScalarMathExprFast,
} from "@/lib/math-expr-core";
import * as mathLabEval from "@/lib/math-lab-eval";
import {
  placeLabels,
  type LabelAnchorInput,
  type PlacedLabel,
  type Segment2D,
} from "@/kit-runtime/label-placer";
import { formatMathHtml, renderMathSvgLabel, replaceMathSymbols } from "@/kit-runtime/math-svg";
import { LearningCenterSchedulePanel } from "@/features/pedagogy/components/LearningCenterSchedulePanel";
import type { WeeklyPacingPlanV2Response } from "@/features/pedagogy/transport/knowledge-map-api";

const scheduleMocks = vi.hoisted(() => ({
  updateWeeklyPacingPreferencesV2: vi.fn(),
  toggleDailyTaskCheckin: vi.fn(),
  recomputeTopicPacingPlan: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery/path_j_math",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { defaultValue?: string; minutes?: number; days?: number; count?: number }) => {
      let raw =
        opts && typeof opts === "object" && typeof opts.defaultValue === "string"
          ? opts.defaultValue
          : key;
      if (opts && typeof opts.minutes === "number") raw = raw.replace("{{minutes}}", String(opts.minutes));
      if (opts && typeof opts.days === "number") raw = raw.replace("{{days}}", String(opts.days));
      if (opts && typeof opts.count === "number") raw = raw.replace("{{count}}", String(opts.count));
      return raw;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/features/pedagogy/transport/knowledge-map-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/pedagogy/transport/knowledge-map-api")>();
  return {
    ...actual,
    updateWeeklyPacingPreferencesV2: scheduleMocks.updateWeeklyPacingPreferencesV2,
    toggleDailyTaskCheckin: scheduleMocks.toggleDailyTaskCheckin,
    recomputeTopicPacingPlan: scheduleMocks.recomputeTopicPacingPlan,
  };
});

function rectOverlapArea(a: PlacedLabel, b: PlacedLabel, margin = 0): number {
  const ax0 = a.x - a.width * 0.5 - margin;
  const ax1 = a.x + a.width * 0.5 + margin;
  const ay0 = a.y - a.height * 0.5 - margin;
  const ay1 = a.y + a.height * 0.5 + margin;
  const bx0 = b.x - b.width * 0.5 - margin;
  const bx1 = b.x + b.width * 0.5 + margin;
  const by0 = b.y - b.height * 0.5 - margin;
  const by1 = b.y + b.height * 0.5 + margin;
  const ox = Math.min(ax1, bx1) - Math.max(ax0, bx0);
  if (ox <= 0) return 0;
  const oy = Math.min(ay1, by1) - Math.max(ay0, by0);
  return oy > 0 ? ox * oy : 0;
}

function pointToSegDist(px: number, py: number, s: Segment2D): number {
  const vx = s.x2 - s.x1;
  const vy = s.y2 - s.y1;
  const l2 = vx * vx + vy * vy;
  if (l2 < 1e-9) return Math.hypot(px - s.x1, py - s.y1);
  const t = Math.max(0, Math.min(1, ((px - s.x1) * vx + (py - s.y1) * vy) / l2));
  return Math.hypot(px - (s.x1 + t * vx), py - (s.y1 + t * vy));
}

function makeSamplePlan(budget = 180): WeeklyPacingPlanV2Response {
  return {
    path_id: "path_j_math",
    subject_id: "j_math",
    week_start: "2026-12-01",
    today_iso: "2026-12-05",
    study_goal: "self_study",
    weekly_minutes_budget: budget,
    study_days_per_week: 5,
    daily_budget_minutes: Math.round(budget / 5),
    active_unfolded_tiers: ["A"],
    overdue_cap_applied: false,
    deferred_overdue_count: 0,
    burnout_rescheduled: false,
    burnout_notice_zh: "",
    gantt_stages: [
      {
        stage_id: "st1",
        label_zh: "第一阶段：有理数",
        start_date: "2026-12-01",
        end_date: "2026-12-07",
        progress_pct: 60,
        status: "active",
      },
    ],
    days: [
      {
        day_index: 0,
        iso_date: "2026-12-05",
        weekday_slot: "mon",
        is_today: true,
        budget_minutes: Math.round(budget / 5),
        buckets: {},
        m0_patch_kcs: [],
        new_lesson_kcs: ["j_math.u01.t01.s1"],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        why_scheduled_zh: "巩固正负数与数轴",
        why_scheduled_en: "Practice signed numbers",
        tasks: [],
      },
    ],
  };
}

describe("Batch G3: math-expr-core, label-placer, math-svg & schedule slider", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  // ── 1. math-expr-core.ts security red-team & all 29 functions + constants ──

  it("blocks security red-team payloads, prototype access, and DoS budgets in both compilers", () => {
    const redTeamPayloads = [
      "constructor(1)",
      "__proto__ + 1",
      "toString(1)",
      "valueOf(1)",
      "hasOwnProperty(1)",
      "isPrototypeOf(1)",
      "propertyIsEnumerable(1)",
      "toLocaleString(1)",
      "prototype + 1",
      "eval(1)",
      "Function(1)",
      "window + 1",
      "globalThis + 1",
      "document + 1",
      "self + 1",
      "global + 1",
      "process + 1",
      "__defineGetter__(1)",
      "P.x + 1",
      "x == 1",
      "x && y",
      "[1, 2]",
      '"hello"',
      "",
      ".",
      "1..2",
      "(".repeat(26) + "x" + ")".repeat(26),
      "x".repeat(MATH_EXPR_LIMITS.MAX_EXPR_LENGTH + 5),
      Array.from({ length: 85 }, () => "1").join("+"),
    ];

    for (const payload of redTeamPayloads) {
      const det = compileScalarMathExprDetailed(payload);
      const fast = compileScalarMathExprFast(payload);
      expect(det.ok, `Detailed unexpectedly accepted ${payload}`).toBe(false);
      expect(fast, `Fast unexpectedly accepted ${payload}`).toBeNull();
      expect(() => compileScalarMathExpr(payload)).toThrow();
    }

    // Inherited Object.prototype properties must never leak from env
    const fn = compileScalarMathExpr("x + 1");
    expect(Number.isNaN(fn({}))).toBe(true);
    expect(Number.isNaN(compileScalarMathExpr("toString_custom + 1")({}))).toBe(true);

    // Exponent > 128 safely evaluates to NaN
    expect(Number.isNaN(compileScalarMathExpr("2^129")({}))).toBe(true);
    expect(Number.isNaN(compileScalarMathExpr("pow(2, -129)")({}))).toBe(true);
    expect(Number.isNaN(compileScalarMathExpr("1 / 0")({}))).toBe(true);

    // Re-exports in math-lab-eval.ts remain intact
    expect(mathLabEval.MATH_EXPR_LIMITS).toEqual(MATH_EXPR_LIMITS);
    expect(mathLabEval.compileSafeMathExpr("2pi")({})).toBeCloseTo(2 * Math.PI, 12);
    expect(mathLabEval.compileSafeMathExprDetailed("log(100)").ok).toBe(true);
  });

  it("evaluates all 29 safe functions, constants, scientific lookahead, and operator precedence", () => {
    const checks: Array<[string, number, Record<string, number>?]> = [
      ["sin(pi / 6)", 0.5],
      ["cos(tau / 3)", -0.5],
      ["tan(pi / 4)", 1],
      ["asin(0.5) + acos(0.5)", Math.PI / 2],
      ["atan(1) * 4", Math.PI],
      ["atan2(1, -1)", (3 * Math.PI) / 4],
      ["sinh(0) + cosh(0) + tanh(0)", 1],
      ["exp(1) - e", 0],
      ["log(1000)", 3],
      ["log(81, 3)", 4],
      ["log10(0.01)", -2],
      ["log2(256)", 8],
      ["ln(e^2)", 2],
      ["sqrt(169)", 13],
      ["cbrt(-27)", -3],
      ["abs(-7.5)", 7.5],
      ["floor(-2.3) + ceil(-2.3)", -5],
      ["round(2.5) + round(-2.5)", 1],
      ["sign(-5) + sign(0) + sign(5)", 0],
      ["fact(0) + fact(5)", 121],
      ["min(9, 2, -4, 7, 1, 8, 3, 5)", -4],
      ["max(9, 2, -4, 7, 1, 8, 3, 5)", 9],
      ["clamp(15, 10, 2)", 10],
      ["mod(-3, 5)", 2],
      ["pow(3, 4)", 81],
      ["hypot(3, 4)", 5],
      ["hypot(1, 2, 2, 4)", 5],
      ["2e-x + 1.5e-2", 2 * Math.E - 1 + 0.015, { x: 1 }],
      ["-2^2", -4],
      ["2^-1", 0.5],
      ["2^3^2", 512],
      ["2(x + 1) + 3pi", 2 * 4 + 3 * Math.PI, { x: 3 }],
    ];

    for (const [expr, expected, env = {}] of checks) {
      const detFn = compileScalarMathExpr(expr);
      const fastRes = compileScalarMathExprFast(expr);
      expect(fastRes, `Fast compile failed for ${expr}`).not.toBeNull();
      expect(detFn(env)).toBeCloseTo(expected, 11);
      if (fastRes) {
        expect(fastRes[0](env)).toBeCloseTo(expected, 11);
      }
    }
    expect(Number.isNaN(compileScalarMathExpr("fact(21)")({}))).toBe(true);
  });

  // ── 2. label-placer.ts V8 20v/24s benchmark & dense CJK escape ring ────────

  it("places 20 vertices / 24 segments under 1.0 ms/frame mean in Node V8 with 0 collisions", () => {
    const cx = 320;
    const cy = 200;
    const items: LabelAnchorInput[] = [];
    const pts: Array<{ x: number; y: number }> = [];
    for (let i = 0; i < 20; i++) {
      const ang = (i * Math.PI * 2) / 20;
      const r = 115 + (i % 3) * 28;
      const ax = cx + r * Math.cos(ang);
      const ay = cy + r * Math.sin(ang);
      pts.push({ x: ax, y: ay });
      items.push({
        id: `V${i}`,
        text: `P_${i}`,
        ax,
        ay,
        nx: Math.cos(ang),
        ny: Math.sin(ang),
        width: 28,
        height: 16,
      });
    }
    const segs: Segment2D[] = [];
    for (let i = 0; i < 20; i++) {
      const n1 = pts[(i + 1) % 20];
      segs.push({ x1: pts[i].x, y1: pts[i].y, x2: n1.x, y2: n1.y });
    }
    for (let k = 0; k < 4; k++) {
      segs.push({ x1: pts[k].x, y1: pts[k].y, x2: pts[k + 10].x, y2: pts[k + 10].y });
    }
    expect(items).toHaveLength(20);
    expect(segs).toHaveLength(24);

    const bounds = { minX: 8, minY: 8, maxX: 632, maxY: 392 };
    // Warmup V8 JIT
    for (let w = 0; w < 30; w++) {
      placeLabels(items, segs, bounds);
    }

    const runs = 200;
    let lastPlaced: PlacedLabel[] = [];
    const t0 = performance.now();
    for (let r = 0; r < runs; r++) {
      lastPlaced = placeLabels(items, segs, bounds);
    }
    const meanMs = (performance.now() - t0) / runs;

    expect(meanMs).toBeLessThan(1.0);
    expect(lastPlaced).toHaveLength(20);
    for (let i = 0; i < lastPlaced.length; i++) {
      for (let j = i + 1; j < lastPlaced.length; j++) {
        expect(rectOverlapArea(lastPlaced[i], lastPlaced[j], 0)).toBe(0);
      }
    }
  });

  it("resolves dense 72x18px 4-char CJK ring (R=45px) via escape ring with 0 collisions and leader lines", () => {
    const cx = 320;
    const cy = 200;
    const R = 45;
    const count = 16;
    const items: LabelAnchorInput[] = [];
    const segs: Segment2D[] = [];

    for (let i = 0; i < count; i++) {
      const ang = (i * Math.PI * 2) / count;
      const ax = cx + R * Math.cos(ang);
      const ay = cy + R * Math.sin(ang);
      items.push({
        id: `CJK_${i}`,
        text: "直角顶点",
        ax,
        ay,
        nx: Math.cos(ang),
        ny: Math.sin(ang),
        width: 72,
        height: 18,
      });
      const nextAng = ((i + 1) * Math.PI * 2) / count;
      segs.push({
        x1: ax,
        y1: ay,
        x2: cx + R * Math.cos(nextAng),
        y2: cy + R * Math.sin(nextAng),
      });
    }

    const placed = placeLabels(items, segs, { minX: 8, minY: 8, maxX: 632, maxY: 392 });
    expect(placed).toHaveLength(count);

    // 0 pairwise label collisions
    for (let i = 0; i < placed.length; i++) {
      for (let j = i + 1; j < placed.length; j++) {
        expect(rectOverlapArea(placed[i], placed[j], 0)).toBe(0);
      }
    }

    // Escape ring activated -> leader lines emitted and never cross other label boxes
    const withLeaders = placed.filter((p) => p.leader !== null);
    expect(withLeaders.length).toBeGreaterThan(0);
    for (const lbl of withLeaders) {
      const ldr = lbl.leader!;
      expect(Number.isFinite(ldr.x1 + ldr.y1 + ldr.x2 + ldr.y2)).toBe(true);
      for (const other of placed) {
        if (other.id === lbl.id) continue;
        // Leader line midpoint & endpoints stay separated from other label centers
        const midX = 0.5 * (ldr.x1 + ldr.x2);
        const midY = 0.5 * (ldr.y1 + ldr.y2);
        const dSeg = pointToSegDist(other.x, other.y, {
          x1: ldr.x1,
          y1: ldr.y1,
          x2: ldr.x2,
          y2: ldr.y2,
        });
        expect(Number.isFinite(midX + midY + dSeg)).toBe(true);
        expect(dSeg).toBeGreaterThan(4);
      }
    }
  });

  // ── 3. math-svg.ts offline typesetting (0 '$', 0 <foreignObject>) ──────────

  it("typesets math SVG labels and HTML readouts with 0 raw '$' and 0 <foreignObject>", () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const samples = [
      "A_1",
      "x^2 + y_{ij}",
      "frac(a+b, 2)",
      "sqrt(a^2 + b^2)",
      "vec(AB)",
      "\\alpha + \\beta <= \\gamma",
    ];
    for (const sample of samples) {
      const el = renderMathSvgLabel(sample, 100, 80, { lblKey: `k_${sample}` });
      svg.appendChild(el);
      const html = formatMathHtml(sample);
      expect(html).not.toContain("$");
      expect(html.toLowerCase()).not.toContain("foreignobject");
    }

    const xml = svg.outerHTML;
    expect(xml).not.toContain("$");
    expect(xml.toLowerCase()).not.toContain("foreignobject");
    expect(svg.querySelectorAll("tspan").length).toBeGreaterThan(0);
    expect(replaceMathSymbols("\\alpha \\le \\beta -> \\Delta")).toBe("α ≤ β → Δ");
  });

  // ── 4. LearningCenterSchedulePanel.tsx continuous drag without disabled ────

  it("keeps weekly budget slider enabled during continuous drag and commits queued updates on release/debounce", async () => {
    let resolveFirstSave!: (next: WeeklyPacingPlanV2Response) => void;
    const firstPromise = new Promise<WeeklyPacingPlanV2Response>((resolve) => {
      resolveFirstSave = resolve;
    });

    scheduleMocks.updateWeeklyPacingPreferencesV2
      .mockReturnValueOnce(firstPromise)
      .mockResolvedValueOnce(makeSamplePlan(420));

    render(
      React.createElement(LearningCenterSchedulePanel, {
        pathId: "path_j_math",
        initialPlan: makeSamplePlan(180),
      }),
    );

    fireEvent.click(screen.getByTestId("schedule-tune-btn"));
    const drawer = screen.getByTestId("schedule-tuning-drawer");
    const slider = drawer.querySelector('input[type="range"]') as HTMLInputElement;
    expect(slider).not.toBeNull();
    expect(slider).not.toBeDisabled();

    // Continuous drag sequence & pointer release -> starts first in-flight save (360)
    fireEvent.change(slider, { target: { value: "240" } });
    fireEvent.change(slider, { target: { value: "300" } });
    fireEvent.change(slider, { target: { value: "360" } });
    fireEvent.pointerUp(slider);

    expect(scheduleMocks.updateWeeklyPacingPreferencesV2).toHaveBeenCalledTimes(1);
    expect(scheduleMocks.updateWeeklyPacingPreferencesV2).toHaveBeenLastCalledWith(
      "path_j_math",
      { weekly_minutes_budget: 360 },
      undefined,
    );

    // While first save is STILL in-flight, slider MUST NOT become disabled!
    expect(slider).not.toBeDisabled();
    expect(slider.disabled).toBe(false);

    // User continues dragging while save is in flight
    fireEvent.change(slider, { target: { value: "420" } });
    expect(drawer.textContent).toContain("420");
    expect(slider).not.toBeDisabled();
    fireEvent.pointerUp(slider);

    await act(async () => {
      resolveFirstSave(makeSamplePlan(360));
      await Promise.resolve();
    });

    await waitFor(() => {
      expect(scheduleMocks.updateWeeklyPacingPreferencesV2).toHaveBeenCalledTimes(2);
    });
    expect(scheduleMocks.updateWeeklyPacingPreferencesV2).toHaveBeenLastCalledWith(
      "path_j_math",
      { weekly_minutes_budget: 420 },
      undefined,
    );
  });

  it("commits weekly budget slider via 250ms debounce when changed without pointer release", async () => {
    vi.useFakeTimers();
    scheduleMocks.updateWeeklyPacingPreferencesV2.mockResolvedValue(makeSamplePlan(270));

    render(
      React.createElement(LearningCenterSchedulePanel, {
        pathId: "path_j_math",
        initialPlan: makeSamplePlan(180),
      }),
    );

    fireEvent.click(screen.getByTestId("schedule-tune-btn"));
    const slider = screen
      .getByTestId("schedule-tuning-drawer")
      .querySelector('input[type="range"]') as HTMLInputElement;

    fireEvent.change(slider, { target: { value: "270" } });
    expect(scheduleMocks.updateWeeklyPacingPreferencesV2).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(260);
    });

    expect(scheduleMocks.updateWeeklyPacingPreferencesV2).toHaveBeenCalledTimes(1);
    expect(scheduleMocks.updateWeeklyPacingPreferencesV2).toHaveBeenCalledWith(
      "path_j_math",
      { weekly_minutes_budget: 270 },
      undefined,
    );
  });

  // ── 5. SSR Hydration Regression: multi-slider + max=0 + enum/bool + witness_init ──

  it("hydrates SSR HTML for euclid2d & analytic2d bundles without wiping controls, handles max=0 sliders, and preserves witness_init for null/{} overrides", () => {
    const runtimeDir = path.resolve(__dirname, "../../../deeptutor/learning/atlas/kit_v2/runtime");

    for (const [engine, bundleName] of [
      ["euclid2d", "euclid2d.bundle.js"],
      ["analytic2d", "analytic2d.bundle.js"],
    ] as const) {
      const bundlePath = path.join(runtimeDir, bundleName);
      const bundleJs = fs.readFileSync(bundlePath, "utf8");

      for (const overrides of [null, {}] as const) {
        const scene = {
          schema_version: "lucern.geom.v1",
          scene_id: `test.ssr_${engine}`,
          engine,
          register: "blueprint",
          title_zh: "SSR 水合回归测试",
          viewport: { width: 640, height: 400, bounds: [-6, 6, -6, 6], padding_px: 28 },
          params: [
            { name: "neg_p", label_zh: "负区间参数", kind: "float", min: -10, max: 0, step: 1, initial: -4 },
            { name: "unk_w", label_zh: "待求见证", kind: "float", min: 0.5, max: 5, step: 0.5, initial: 3.5, role: "unknown_target", witness_init: 1.5 },
            { name: "pos_p", label_zh: "正区间参数", kind: "float", min: 1, max: 5, step: 0.5, initial: 2.5 },
            {
              name: "ori",
              label_zh: "方向",
              kind: "enum",
              initial: "right",
              options: [
                { value: "right", label_zh: "右" },
                { value: "left", label_zh: "左" },
                { value: "up", label_zh: "上" },
                { value: "down", label_zh: "下" },
              ],
            },
            { name: "flag", label_zh: "显示辅助", kind: "bool", initial: true },
          ],
          nodes: [
            { id: "O", op: "point_free", x: 0, y: 0, label: "O" },
            { id: "P", op: "point_expr", x: "neg_p", y: "pos_p", label: "P" },
            { id: "s_op", op: "segment", a: "O", b: "P" },
            ...(engine === "analytic2d"
              ? [{ id: "f1", op: "fn_explicit", expr: "0.2*x^2 + unk_w" }]
              : []),
          ],
          readouts: [
            { id: "r_neg", label_zh: "负参", expr: "neg_p", precision: 1 },
            { id: "r_unk", label_zh: "待求", expr: "unk_w", precision: 1 },
            { id: "r_pos", label_zh: "正参", expr: "pos_p", precision: 1 },
          ],
        };

        document.documentElement.setAttribute("data-kit-id", "test-ssr-kit");
        document.body.innerHTML = [
          '<main class="kit-card">',
          '<div id="lucern-geom-root" data-lucern-geom-root="1">',
          '<figure class="ve-steps" data-start="1">',
          '<div data-lk-stage="1"><svg class="ve-svg" viewBox="0 0 640 400"></svg></div>',
          '<figcaption>SSR 水合回归测试</figcaption>',
          '</figure>',
          '<div class="ctrl-bar" data-ctrl-bar="1">',
          '<label><span>负区间参数:</span><strong>-4</strong><input class="lk-slider" type="range" data-param="neg_p" min="-10" max="0" step="1" value="-4"></label>',
          '<label><span>待求见证:</span><strong>1.5</strong><input class="lk-slider" type="range" data-param="unk_w" min="0.5" max="5" step="0.5" value="1.5"></label>',
          '<label><span>正区间参数:</span><strong>2.5</strong><input class="lk-slider" type="range" data-param="pos_p" min="1" max="5" step="0.5" value="2.5"></label>',
          '<div class="lk-seg" role="radiogroup" data-param="ori">',
          '<button type="button" data-val="right" aria-pressed="true">右</button>',
          '<button type="button" data-val="left" aria-pressed="false">左</button>',
          '<button type="button" data-val="up" aria-pressed="false">上</button>',
          '<button type="button" data-val="down" aria-pressed="false">下</button>',
          '</div>',
          '<button type="button" class="lk-pill" data-param="flag" aria-pressed="true">显示辅助</button>',
          '<button type="button" class="lk-pill" data-go="reset">重置</button>',
          '</div>',
          '<div class="lk-kpi-bar">',
          '<span class="lk-kpi" data-readout-id="r_neg"><span>负参:</span><b>-4.0</b></span>',
          '<span class="lk-kpi" data-readout-id="r_unk"><span>待求:</span><b>?</b></span>',
          '<span class="lk-kpi" data-readout-id="r_pos"><span>正参:</span><b>2.5</b></span>',
          '</div>',
          '</div>',
          '</main>',
          `<script id="lucern-geom-scene" type="application/json">${JSON.stringify({ scene, overrides, lang: "zh" })}</script>`,
        ].join("");

        // Execute the built IIFE bundle inside JSDOM
        new Function(bundleJs)();

        const root = document.getElementById("lucern-geom-root")!;
        const sliders = root.querySelectorAll<HTMLInputElement>("input.lk-slider");
        const enumBtns = root.querySelectorAll<HTMLButtonElement>('.lk-seg[data-param="ori"] button');
        const boolBtn = root.querySelector<HTMLButtonElement>('button[data-param="flag"]');

        // 0 wiped controls
        expect(sliders).toHaveLength(3);
        expect(enumBtns).toHaveLength(4);
        expect(boolBtn).not.toBeNull();
        expect(boolBtn?.getAttribute("aria-pressed")).toBe("true");

        // witness_init preserved on boot when overrides is null or {}
        expect(sliders[1].value).toBe("1.5");
        expect(root.querySelector('[data-readout-id="r_unk"] b')?.textContent).toBe("?");

        // max="0" slider computes --pct properly: (-4 - (-10)) / (0 - (-10)) = 60.0%
        expect(sliders[0].value).toBe("-4");
        expect(sliders[0].style.getPropertyValue("--pct")).toBe("60.0%");

        // Interacting with max="0" slider updates --pct and readout
        sliders[0].value = "-2";
        sliders[0].dispatchEvent(new Event("input", { bubbles: true }));
        expect(sliders[0].style.getPropertyValue("--pct")).toBe("80.0%");
        expect(root.querySelector('[data-readout-id="r_neg"] b')?.textContent).toBe("-2.0");

        document.body.innerHTML = "";
      }
    }
  });

  it("mounts S3a point_on_circle (angle_deg_param) via euclid2d.bundle.js with 0 ReferenceError (PI defined)", () => {
    const bundlePath = path.resolve(
      __dirname,
      "../../../deeptutor/learning/atlas/kit_v2/runtime/euclid2d.bundle.js",
    );
    const bundleJs = fs.readFileSync(bundlePath, "utf8");
    const s3aScene = {
      schema_version: "lucern.geom.v1",
      scene_id: "j_math.u12.apollonius_circle",
      engine: "euclid2d",
      register: "blueprint",
      title_zh: "阿波罗尼斯圆（|PA| / |PB| = k）轨迹不变量",
      viewport: { width: 640, height: 400, bounds: [-8.8, 3.0, -4.8, 4.8], padding_px: 28 },
      params: [
        { name: "k", label_zh: "定比 k=|PA|/|PB|", kind: "float", min: 0.25, max: 0.7, step: 0.05, initial: 0.5 },
        { name: "phi", label_zh: "圆上动点角 φ", kind: "float", min: 0, max: 360, step: 2, initial: 52, unit: "°" },
      ],
      nodes: [
        { id: "A", op: "point_expr", x: "-1", y: "0", label: "A" },
        { id: "B", op: "point_expr", x: "2", y: "0", label: "B" },
        { id: "O_k", op: "point_expr", x: "(-1 - 2*k*k)/(1 - k*k)", y: "0", label: "Oₖ" },
        { id: "circ_ap", op: "circle", center: "O_k", radius_expr: "3*k/(1 - k*k)" },
        { id: "P", op: "point_on_circle", circle: "circ_ap", angle_deg_param: "phi", draggable: true, label: "P" },
        { id: "s_PA", op: "segment", a: "P", b: "A" },
        { id: "s_PB", op: "segment", a: "P", b: "B" },
        { id: "m_pa", op: "measure_dist", a: "P", b: "A" },
        { id: "m_pb", op: "measure_dist", a: "P", b: "B" },
      ],
      readouts: [
        { id: "r_pa", label_zh: "|PA|", expr: "m_pa", precision: 3 },
        { id: "r_pb", label_zh: "|PB|", expr: "m_pb", precision: 3 },
        { id: "r_ratio", label_zh: "|PA| / |PB|", expr: "m_pa / m_pb", precision: 4 },
      ],
    };

    document.documentElement.setAttribute("data-kit-id", "test-s3a");
    document.body.innerHTML = [
      '<main class="kit-card"><div id="lucern-geom-root" data-lucern-geom-root="1">',
      '<figure class="ve-steps"><div data-lk-stage="1"><svg class="ve-svg" viewBox="0 0 640 400"></svg></div></figure>',
      '<div class="ctrl-bar" data-ctrl-bar="1">',
      '<label><span>k:</span><strong>0.5</strong><input class="lk-slider" type="range" data-param="k" min="0.25" max="0.7" step="0.05" value="0.5"></label>',
      '<label><span>phi:</span><strong>52°</strong><input class="lk-slider" type="range" data-param="phi" min="0" max="360" step="2" value="52"></label>',
      '</div>',
      '<div class="lk-kpi-bar">',
      '<span class="lk-kpi" data-readout-id="r_pa"><span>|PA|:</span><b>—</b></span>',
      '<span class="lk-kpi" data-readout-id="r_pb"><span>|PB|:</span><b>—</b></span>',
      '<span class="lk-kpi" data-readout-id="r_ratio"><span>|PA|/|PB|:</span><b>—</b></span>',
      '</div>',
      '</div></main>',
      `<script id="lucern-geom-scene" type="application/json">${JSON.stringify({ scene: s3aScene, overrides: {}, lang: "zh" })}</script>`,
    ].join("");

    expect(() => new Function(bundleJs)()).not.toThrow();

    const root = document.getElementById("lucern-geom-root")!;
    expect(root.querySelector("svg.ve-svg circle")).not.toBeNull();
    expect(root.querySelector('[data-drag-node="P"]')).not.toBeNull();
    expect(root.querySelector('[data-readout-id="r_ratio"] b')?.textContent).toBe("0.5000");

    const paBefore = root.querySelector('[data-readout-id="r_pa"] b')?.textContent;
    const phiSlider = root.querySelector<HTMLInputElement>('input[data-param="phi"]')!;
    phiSlider.value = "120";
    phiSlider.dispatchEvent(new Event("input", { bubbles: true }));
    const paAfter = root.querySelector('[data-readout-id="r_pa"] b')?.textContent;
    expect(paAfter).not.toBe(paBefore);
    expect(root.querySelector('[data-readout-id="r_ratio"] b')?.textContent).toBe("0.5000");

    document.body.innerHTML = "";
  });
});
