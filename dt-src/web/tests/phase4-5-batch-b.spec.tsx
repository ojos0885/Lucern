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
import enApp from "@/locales/en/app.json";
import zhApp from "@/locales/zh/app.json";

const RAW_MATH_DOLLAR_RE = /\$\$[^$]+\$\$|\$[^$\n]{1,120}\$/;
const INTERNAL_JARGON_RE =
  /\b(FSRS|BKT|KST|KC|CBM|JSON|API|LLM|prebaked|offline-pack)\b/i;

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  saveAnnotation: vi.fn(),
  publishAnnotationsChange: vi.fn(),
  copyText: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiUrl: (url: string) => url,
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
}));

vi.mock("@/lib/reading-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    saveAnnotation: (...args: unknown[]) => mocks.saveAnnotation(...args),
  };
});

vi.mock("@/lib/reading-annotation-sync", () => ({
  publishAnnotationsChange: (...args: unknown[]) =>
    mocks.publishAnnotationsChange(...args),
  subscribeToAnnotationsChange: () => () => undefined,
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material: null,
    annotations: [],
    loading: false,
    error: null,
    openMaterial: vi.fn(),
    closeMaterial: vi.fn(),
    saveMark: vi.fn(),
    removeMark: vi.fn(),
    mergeMark: vi.fn(),
    dismissError: vi.fn(),
    setError: vi.fn(),
    reportViewport: vi.fn(),
  }),
}));

vi.mock("@/lib/clipboard", () => ({
  copyText: (...args: unknown[]) => mocks.copyText(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

import {
  clearOfflineKcPackCache,
  fetchOfflineKcPack,
  type OfflineKcPackResponse,
  type StepScaffoldSessionResponse,
  type StepSubmitRequest,
  type StepSubmitResponse,
} from "@/lib/learning-api";
import type { BtwResponse } from "@/lib/session-api";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { BtwOverlay } from "@/components/shared/BtwOverlay";

function makePack(
  overrides: Partial<OfflineKcPackResponse> = {},
): OfflineKcPackResponse {
  return {
    kc_id: "h_math.u07.t02.s2",
    subject_id: "h_math",
    feynman_card: {
      sub_kc_id: "h_math.u07.t02.s2",
      subject_id: "h_math",
      unit_id: "u07",
      topic_id: "t02",
      tier: "A",
      name_zh: "台体体积公式",
      intuition_30s_zh:
        "把棱台看成大棱锥截去顶部小棱锥，体积介于两底面柱体之间：$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$。",
      why_invent_zh:
        "直接先补全成完整棱锥再相减，每题都要相似比三次方太慢，配方后只需代两底面积 $S_1, S_2$。",
      boundary_counterexample_zh:
        "公式要求上下底面必须严格平行；若侧面是曲面或两底不平行，$h$ 就不是统一高，不能直接套用。",
      top3_pitfalls_zh: [
        {
          code: "pitfall_1",
          tip_zh: "漏掉中间几何平均项 $\\sqrt{S_1 S_2}$，误写成 $\\frac{1}{3}h(S_1+S_2)$。",
        },
        {
          code: "pitfall_2",
          tip_zh: "把棱台斜高直接当成垂直高 $h$ 代入。",
        },
      ],
    },
    step_branches: {
      s1: {
        step_id: "s1",
        why_this_step_zh:
          "先算出几何平均项 $\\sqrt{S_1 S_2}$，它补足了截面从 $S_1$ 渐变到 $S_2$ 的过渡贡献。",
        everyday_analogy_zh:
          "就像梯形桶装水，容积既不是只看桶底也不是只看桶口，还要看中间截面的 $\\sqrt{S_1 S_2}$。\n⚠️ 注意：类比假设桶壁是直的且上下底平行，弯曲花瓶不适用。",
      },
      s2: {
        step_id: "s2",
        why_this_step_zh: "把三项之和乘以 $\\frac{1}{3}h$ 得到最终体积。",
        everyday_analogy_zh:
          "就像梯形桶装水，容积既不是只看桶底也不是只看桶口，还要看中间截面的 $\\sqrt{S_1 S_2}$。\n⚠️ 注意：类比假设桶壁是直的且上下底平行，弯曲花瓶不适用。",
      },
    },
    misconception_branches: {
      hm_frustum_cone_mix: {
        code: "hm_frustum_cone_mix",
        socratic_zh:
          "先别急着改数！试着令 $S_1 = S_2 = S$，看看你的公式算出来是不是柱体体积 $Sh$？再令 $S_1 = 0$，看看是不是锥体 $\\frac{1}{3}S_2 h$？",
      },
    },
    has_prebaked_tree: true,
    ...overrides,
  };
}

function makeSession(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "step_b3_1",
    path_id: "path_h_math",
    problem_id: "prob_b3_1",
    atlas_kc_id: "h_math.u07.t02.s2",
    subject_id: "h_math",
    unit_id: "u07",
    kc_name_zh: "台体体积公式（$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$）",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "practiced_assisted",
    stem_zh: "正四棱台上下底面积分别为 $4$ 与 $9$，高 $h=3$，求体积。",
    stem_en: "",
    angle: "standard",
    unseen: false,
    explicit_worked_example_mode: false,
    can_use_hints: true,
    cbm_required: false,
    current_step_index: 0,
    total_steps: 2,
    completed_step_ids: [],
    hint_levels_used: {},
    steps: [
      {
        step_id: "s1",
        step_index: 1,
        kc_id: "h_math.u07.t02.s2",
        prompt_zh: "计算几何平均项 $\\sqrt{S_1 S_2}$：",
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
      {
        step_id: "s2",
        step_index: 2,
        kc_id: "h_math.u07.t02.s2",
        prompt_zh: "求台体最终体积 $V$：",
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
    visualizer_engine: "",
    visualizer_template_id: "",
    ...overrides,
  };
}

const EXPECTED_PHASE4_5_KEYS = [
  "phase4_5.feynman.toggleLabel",
  "phase4_5.feynman.expand",
  "phase4_5.feynman.collapse",
  "phase4_5.feynman.intuitionLabel",
  "phase4_5.feynman.whyInventLabel",
  "phase4_5.feynman.boundaryLabel",
  "phase4_5.feynman.pitfallsLabel",
  "phase4_5.stepCard.whyThisStepBtn",
  "phase4_5.stepCard.analogyBtn",
  "phase4_5.stepCard.whyThisStepHeading",
  "phase4_5.stepCard.analogyHeading",
  "phase4_5.stepCard.continuedAnalogyBadge",
  "phase4_5.stepCard.socraticGuidanceTitle",
  "phase4_5.btw.instantOfflineBadge",
];

describe("Phase 4.5 Batch B · 0-API Feynman Card, Offline Step Chips & /btw Badge", () => {
  let enDict: Record<string, string> = {};
  let zhDict: Record<string, string> = {};

  beforeAll(() => {
    const i18n = initI18n("zh");
    const fragEnPath = path.resolve(
      __dirname,
      "../locales/fragments/phase4_5_batch_b.en.json",
    );
    const fragZhPath = path.resolve(
      __dirname,
      "../locales/fragments/phase4_5_batch_b.zh.json",
    );
    const fragEn = fs.existsSync(fragEnPath)
      ? (JSON.parse(fs.readFileSync(fragEnPath, "utf8")) as Record<string, string>)
      : {};
    const fragZh = fs.existsSync(fragZhPath)
      ? (JSON.parse(fs.readFileSync(fragZhPath, "utf8")) as Record<string, string>)
      : {};

    enDict = { ...(enApp as Record<string, string>), ...fragEn };
    zhDict = { ...(zhApp as Record<string, string>), ...fragZh };

    i18n.addResourceBundle("en", "app", enDict, true, true);
    i18n.addResourceBundle("zh", "app", zhDict, true, true);
  });

  beforeEach(async () => {
    vi.clearAllMocks();
    clearOfflineKcPackCache();
    localStorage.clear();
    const i18n = initI18n("zh");
    await i18n.changeLanguage("zh");
  });

  afterEach(() => {
    cleanup();
  });

  it("maintains 100% EN/ZH parity, zero developer jargon, and zero shadow stacking in StepScaffoldCard", () => {
    for (const key of EXPECTED_PHASE4_5_KEYS) {
      expect(enDict[key], `en missing ${key}`).toBeTruthy();
      expect(zhDict[key], `zh missing ${key}`).toBeTruthy();
      expect(enDict[key]).not.toMatch(INTERNAL_JARGON_RE);
      expect(zhDict[key]).not.toMatch(INTERNAL_JARGON_RE);
    }

    const fragEnPath = path.resolve(
      __dirname,
      "../locales/fragments/phase4_5_batch_b.en.json",
    );
    const fragZhPath = path.resolve(
      __dirname,
      "../locales/fragments/phase4_5_batch_b.zh.json",
    );
    if (fs.existsSync(fragEnPath) && fs.existsSync(fragZhPath)) {
      const fEn = JSON.parse(fs.readFileSync(fragEnPath, "utf8")) as Record<string, string>;
      const fZh = JSON.parse(fs.readFileSync(fragZhPath, "utf8")) as Record<string, string>;
      expect(Object.keys(fEn).sort()).toEqual(Object.keys(fZh).sort());
    }

    const scaffoldSrc = fs.readFileSync(
      path.resolve(__dirname, "../components/space/learning/StepScaffoldCard.tsx"),
      "utf8",
    );
    expect(scaffoldSrc).not.toMatch(/\bshadow-/);
  });

  it("fetchOfflineKcPack caches 200 & 404 per kc_id and does NOT cache transient 5xx or network failures", async () => {
    const pack = makePack();
    mocks.apiFetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => pack,
    });

    const first = await fetchOfflineKcPack("h_math.u07.t02.s2", "ws_b");
    expect(first).toEqual(pack);
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    expect(String(mocks.apiFetch.mock.calls[0]?.[0])).toContain(
      "/api/mastery-paths/offline-pack/h_math.u07.t02.s2",
    );

    // Second call hits in-memory cache -> 0 network requests
    const cached = await fetchOfflineKcPack("h_math.u07.t02.s2", "ws_b");
    expect(cached).toEqual(pack);
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);

    // Genuine 404 is cached as null
    mocks.apiFetch.mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ detail: "Not found" }),
    });
    expect(await fetchOfflineKcPack("missing.kc")).toBeNull();
    expect(await fetchOfflineKcPack("missing.kc")).toBeNull();
    expect(mocks.apiFetch).toHaveBeenCalledTimes(2);

    // Transient 500 is NOT cached -> subsequent retry succeeds
    mocks.apiFetch.mockResolvedValueOnce({
      ok: false,
      status: 500,
      json: async () => ({ detail: "Internal error" }),
    });
    expect(await fetchOfflineKcPack("transient.kc")).toBeNull();
    expect(mocks.apiFetch).toHaveBeenCalledTimes(3);

    mocks.apiFetch.mockRejectedValueOnce(new Error("network down"));
    expect(await fetchOfflineKcPack("transient.kc")).toBeNull();
    expect(mocks.apiFetch).toHaveBeenCalledTimes(4);

    const recoveredPack = makePack({ kc_id: "transient.kc" });
    mocks.apiFetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => recoveredPack,
    });
    expect(await fetchOfflineKcPack("transient.kc")).toEqual(recoveredPack);
    expect(mocks.apiFetch).toHaveBeenCalledTimes(5);

    // Blank kcId returns null with 0 fetches
    expect(await fetchOfflineKcPack("   ")).toBeNull();
    expect(mocks.apiFetch).toHaveBeenCalledTimes(5);
  });

  it("StepScaffoldCard renders collapsed Feynman toggle, <50ms 0-API chips with KaTeX & ⚠️ highlight, continued analogy badge, and Socratic card without touching hints", async () => {
    const pack = makePack();
    mocks.apiFetch.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => pack,
    });

    const onRequestHint = vi.fn();
    let submitCount = 0;
    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => {
        submitCount += 1;
        if (submitCount === 1) {
          return {
            session_id: req.session_id,
            step_id: req.step_id,
            step_index: 1,
            is_correct: false,
            sub_scaffold_correct: null,
            hint_level_used: 0,
            misconception_code: "hm_frustum_cone_mix",
            misconception_tag_zh: "棱台与柱/锥体混用",
            bridge_zh: "检查上下底面积的过渡项。",
            bridge_en: "",
            feedback_zh: "再想一想。",
            feedback_en: "",
            grading_tier: "numeric",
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
        }
        return {
          session_id: req.session_id,
          step_id: req.step_id,
          step_index: 1,
          is_correct: true,
          sub_scaffold_correct: null,
          hint_level_used: 0,
          misconception_code: "",
          misconception_tag_zh: "",
          bridge_zh: "",
          bridge_en: "",
          feedback_zh: "",
          feedback_en: "",
          grading_tier: "numeric",
          next_step_index: 1,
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
      },
    );

    const { container } = render(
      <StepScaffoldCard
        pathId="path_h_math"
        session={makeSession()}
        onRequestHint={onRequestHint}
        onSubmitStep={onSubmitStep}
        workspaceId="ws_b"
      />,
    );

    const feynmanToggle = await screen.findByTestId("step-feynman-toggle");
    expect(feynmanToggle).toHaveAttribute("aria-expanded", "false");
    const collapsed = screen.getByTestId("step-feynman-panel");
    expect(collapsed).not.toBeVisible();
    expect(collapsed).toHaveAttribute("hidden");
    expect(feynmanToggle).toHaveAttribute("aria-controls", collapsed.id);
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);

    // Expand Feynman card in < 50ms with 0 extra network calls
    const t0 = performance.now();
    fireEvent.click(feynmanToggle);
    const panel = screen.getByTestId("step-feynman-panel");
    const elapsedFeynman = performance.now() - t0;
    expect(elapsedFeynman).toBeLessThan(50);
    expect(panel).toBe(collapsed);
    expect(panel).toBeVisible();
    expect(feynmanToggle).toHaveAttribute("aria-expanded", "true");
    expect(panel.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(panel.querySelectorAll(".katex-error")).toHaveLength(0);
    expect(panel.textContent ?? "").not.toMatch(RAW_MATH_DOLLAR_RE);
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);

    // Click [为什么这一步] -> <50ms, KaTeX, hint_level_used untouched
    const whyBtn = screen.getByTestId("step-offline-why-btn");
    const t1 = performance.now();
    fireEvent.click(whyBtn);
    const guidanceBox = screen.getByTestId("step-offline-guidance-box");
    expect(performance.now() - t1).toBeLessThan(50);
    expect(guidanceBox).toHaveTextContent("过渡贡献");
    expect(guidanceBox.querySelector(".katex")).not.toBeNull();
    expect(guidanceBox.textContent ?? "").not.toMatch(RAW_MATH_DOLLAR_RE);
    expect(onRequestHint).not.toHaveBeenCalled();
    expect(screen.getByTestId("step-hint-btn")).toHaveTextContent("0/2");

    // Click [换个生活类比] -> highlights ⚠️ boundary warning, 0 hints used
    const analogyBtn = screen.getByTestId("step-offline-analogy-btn");
    const t2 = performance.now();
    fireEvent.click(analogyBtn);
    expect(performance.now() - t2).toBeLessThan(50);
    const warningBox = screen.getByTestId("step-offline-analogy-warning");
    expect(warningBox).toHaveTextContent("⚠️");
    expect(warningBox.className).toContain("var(--warning-surface)");
    expect(screen.queryByTestId("step-offline-continued-analogy-badge")).toBeNull();
    expect(onRequestHint).not.toHaveBeenCalled();
    expect(screen.getByTestId("step-hint-btn")).toHaveTextContent("0/2");

    // Wrong answer with matching misconception_code -> renders Socratic guidance card
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "13" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    const socraticCard = await screen.findByTestId("step-offline-socratic-card");
    expect(socraticCard).toHaveTextContent("先别急着改数");
    expect(socraticCard.querySelector(".katex")).not.toBeNull();
    expect(socraticCard.textContent ?? "").not.toMatch(RAW_MATH_DOLLAR_RE);

    // Correct answer for s1 advances to s2 -> resets step guidance box & keeps fetch count at 1
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "6" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    await screen.findByTestId("step-active-panel-2");
    expect(screen.queryByTestId("step-offline-guidance-box")).toBeNull();
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);

    // On s2, analogy matches s1 -> displays continuedAnalogyBadge
    fireEvent.click(screen.getByTestId("step-offline-analogy-btn"));
    expect(
      screen.getByTestId("step-offline-continued-analogy-badge"),
    ).toHaveTextContent("沿用上一步类比");
    // A subsequent render must not clear a click made on the new step.
    const response = screen.getByTestId("step-answer-input");
    fireEvent.change(response, { target: { value: "17" } });
    expect(screen.getByTestId("step-offline-analogy-btn")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByTestId("step-offline-why-btn"));
    expect(screen.queryByTestId("step-offline-continued-analogy-badge")).toBeNull();
    expect(screen.getByTestId("step-answer-input")).toBe(response);
    expect((response as HTMLInputElement).value).toBe("17");
    expect(onRequestHint).not.toHaveBeenCalled();
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    expect(container.querySelectorAll(".katex-error")).toHaveLength(0);
    expect(container.textContent ?? "").not.toMatch(INTERNAL_JARGON_RE);
  });

  it.each(["intuition_30s_zh", "why_invent_zh"] as const)(
    "distinguishes a shared lesson explanation (%s) from a step-specific hint",
    async (field) => {
      const pack = makePack();
      const card = pack.feynman_card!;
      pack.step_branches.s1.why_this_step_zh = "  " + card[field] + "  ";
      mocks.apiFetch.mockResolvedValue({ ok: true, status: 200, json: async () => pack });
      render(<StepScaffoldCard pathId="path_h_math" session={makeSession()} />);
      const why = await screen.findByTestId("step-offline-why-btn");
      expect(why).toHaveTextContent("本节原理");
      fireEvent.click(why);
      const panel = screen.getByTestId("step-offline-guidance-box");
      expect(panel).toHaveTextContent("本节原理");
      expect(panel).not.toHaveTextContent("这一步的思路");
      expect(screen.getByTestId("step-offline-analogy-btn")).toHaveTextContent("本节类比");
      expect(screen.getByTestId("step-hint-btn")).toHaveTextContent("0/2");
      expect(mocks.apiFetch).toHaveBeenCalledOnce();
    },
  );

  it("StepScaffoldCard resets feynmanOpen and offlineChipMode when switching session_id or mode on the same atlas_kc_id", async () => {
    mocks.apiFetch.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => makePack(),
    });

    const l1Session = makeSession({ session_id: "sess_l1", mode: "L1" });
    const { rerender } = render(
      <StepScaffoldCard pathId="path_h_math" session={l1Session} />,
    );

    const feynmanToggle = await screen.findByTestId("step-feynman-toggle");
    fireEvent.click(feynmanToggle);
    expect(screen.getByTestId("step-feynman-panel")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("step-offline-why-btn"));
    expect(screen.getByTestId("step-offline-guidance-box")).toBeInTheDocument();

    // Switch to L2 session on the exact same atlas_kc_id and s1
    rerender(
      <StepScaffoldCard
        pathId="path_h_math"
        session={makeSession({
          session_id: "sess_l2",
          mode: "L2",
          phase: "p5_l2_transfer",
          cbm_required: true,
          can_use_hints: false,
        })}
      />,
    );

    expect(screen.getByTestId("step-feynman-toggle")).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByTestId("step-feynman-panel")).not.toBeVisible();
    expect(screen.queryByTestId("step-offline-guidance-box")).toBeNull();
  });

  it("StepScaffoldCard degrades gracefully when offline pack fails (500) without blocking solving", async () => {
    mocks.apiFetch.mockResolvedValue({
      ok: false,
      status: 500,
      json: async () => ({ detail: "Service unavailable" }),
    });
    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => ({
        session_id: req.session_id,
        step_id: req.step_id,
        step_index: 1,
        is_correct: true,
        sub_scaffold_correct: null,
        hint_level_used: 0,
        misconception_code: "",
        misconception_tag_zh: "",
        bridge_zh: "",
        bridge_en: "",
        feedback_zh: "",
        feedback_en: "",
        grading_tier: "numeric",
        next_step_index: 1,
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
      }),
    );

    render(
      <StepScaffoldCard
        pathId="path_h_math"
        session={makeSession()}
        onSubmitStep={onSubmitStep}
      />,
    );

    await waitFor(() => expect(mocks.apiFetch).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId("step-feynman-toggle")).toBeNull();
    expect(screen.queryByTestId("step-offline-why-btn")).toBeNull();
    expect(screen.queryByTestId("step-offline-analogy-btn")).toBeNull();

    // Student can still submit step normally
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "6" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    await screen.findByTestId("step-active-panel-2");
    expect(onSubmitStep).toHaveBeenCalledTimes(1);
  });

  it("BtwOverlay shows instantOfflineBadge for source='prebaked_offline' and omits it for 'llm'/'fallback'/no_llm_configured", async () => {
    const makeBtw = (overrides: Partial<BtwResponse> = {}): BtwResponse => ({
      answer: "核心直觉：$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$。",
      spoiler_guarded: false,
      spoiler_notice: "",
      status: "ok",
      copyable_prompt: "",
      latency_ms: 4,
      source: "prebaked_offline",
      ...overrides,
    });

    mocks.apiFetch
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => makeBtw({ source: "prebaked_offline" }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => makeBtw({ source: "llm", latency_ms: 820 }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => makeBtw({ source: "fallback", latency_ms: 5 }),
      });

    render(
      <BtwOverlay
        open
        onClose={vi.fn()}
        initialQuestion="为什么这一步"
        stepScaffoldSessionId="step_b3_1"
      />,
    );

    const badge = await screen.findByTestId("btw-instant-offline-badge");
    expect(badge).toHaveTextContent("离线秒答");

    // Second question with source='llm' must NOT add a second badge
    const input = screen.getByTestId("btw-followup-input");
    fireEvent.change(input, { target: { value: "进一步推导一下" } });
    fireEvent.click(screen.getByTestId("btw-submit-btn"));
    await waitFor(() =>
      expect(screen.getAllByTestId("btw-answer-text")).toHaveLength(2),
    );
    expect(screen.getAllByTestId("btw-instant-offline-badge")).toHaveLength(1);

    // Third question with source='fallback' must NOT add a badge
    fireEvent.change(input, { target: { value: "再举例" } });
    fireEvent.click(screen.getByTestId("btw-submit-btn"));
    await waitFor(() =>
      expect(screen.getAllByTestId("btw-answer-text")).toHaveLength(3),
    );
    expect(screen.getAllByTestId("btw-instant-offline-badge")).toHaveLength(1);

    // Check English label parity
    await act(async () => {
      const i18n = initI18n();
      await i18n.changeLanguage("en");
    });
    expect(badge).toHaveTextContent("Instant Offline");
  });
});
