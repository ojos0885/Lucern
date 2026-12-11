import React from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import enApp from "@/locales/en/app.json";
import zhApp from "@/locales/zh/app.json";
import type {
  StepScaffoldSessionResponse,
  StepSubmitRequest,
  StepSubmitResponse,
} from "@/lib/learning-api";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (orig) => {
  const actual =
    await orig<typeof import("@/features/pedagogy/transport/guidance-policy-api")>();
  return {
    ...actual,
    getGuidancePolicy: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchOfflineKcPack: vi.fn().mockResolvedValue(null),
  };
});

beforeAll(() => {
  const i18n = initI18n("zh");
  i18n.addResourceBundle("en", "app", enApp, true, true);
  i18n.addResourceBundle("zh", "app", zhApp, true, true);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function makeSession(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "sess_g7_seal_1",
    path_id: "path_h_math",
    problem_id: "prob_g7_seal_1",
    atlas_kc_id: "h_math.u07.t02.s2",
    subject_id: "h_math",
    unit_id: "u07",
    kc_name_zh: "台体体积公式",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "practiced_assisted",
    stem_zh: "水平放置的平面图形经斜二测画法得到的直观图面积为 $S' = 2\\sqrt{2}$，求原图形面积 $S$。",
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
        prompt_zh: "选择正确的面积换算关系：",
        prompt_en: "",
        answer_type: "choice",
        options: ["S = 2√2 · S'", "S = (√2/4) · S'", "S = 2 · S'"],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
        completed: false,
        hint_level_used: 0,
        max_hints: 3,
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
      "<html><head><title>棱台截面积演示</title></head><body><div id='kit'>Kit v2</div></body></html>",
    diagram_svg:
      '<svg viewBox="0 0 420 260" role="img" aria-label="Frustum"><rect x="0" y="0" width="420" height="260" fill="#FAF8F5"/><polygon points="80,180 280,180 230,50 130,50" fill="none" stroke="#2A2622" /></svg>',
    ...overrides,
  };
}

describe("G7-Seal Track T4 StepScaffoldCard UI Guards", () => {
  it("renders canonical A/B/C badges for both list-shaped and dict-shaped options while preserving opt.key submission", async () => {
    const submitted: StepSubmitRequest[] = [];
    const onSubmitStep = vi.fn(async (req: StepSubmitRequest): Promise<StepSubmitResponse> => {
      submitted.push(req);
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
        feedback_zh: "回答正确",
        feedback_en: "Correct",
        grading_tier: "deterministic",
        next_step_index: 1,
        session_completed: true,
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
    });

    // 1) List-shaped options: opt.key is the full option sentence, badge MUST show A/B/C
    const listSession = makeSession({
      session_id: "sess_list_opts",
      visualizer_html: "",
      diagram_svg: "",
    });
    const { rerender } = render(
      <StepScaffoldCard
        pathId="path_h_math"
        session={listSession}
        onSubmitStep={onSubmitStep}
      />,
    );
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    const optB = screen.getByTestId("step-choice-S = (√2/4) · S'");
    const badgeB = optB.querySelector("span.h-6.w-6");
    expect(badgeB?.textContent?.trim()).toBe("B");
    expect(optB.textContent).toContain("S = (√2/4) · S'");

    const optA = screen.getByTestId("step-choice-S = 2√2 · S'");
    expect(optA.querySelector("span.h-6.w-6")?.textContent?.trim()).toBe("A");
    const optC = screen.getByTestId("step-choice-S = 2 · S'");
    expect(optC.querySelector("span.h-6.w-6")?.textContent?.trim()).toBe("C");

    fireEvent.click(optB);
    expect(optB).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    await waitFor(() => {
      expect(submitted).toHaveLength(1);
    });
    expect(submitted[0].answer).toBe("S = (√2/4) · S'");

    // 2) Dict-shaped options with non-letter keys: badge still renders A/B/C and submits opt.key
    const dictSession = makeSession({
      session_id: "sess_dict_opts",
      visualizer_html: "",
      diagram_svg: "",
      steps: [
        {
          ...listSession.steps[0],
          options: {
            opt_ok: "软塑料瓶",
            opt_w1: "气球",
            opt_w2: "喷泉",
          },
        },
      ],
    });
    rerender(
      <StepScaffoldCard
        pathId="path_j_chem"
        session={dictSession}
        onSubmitStep={onSubmitStep}
      />,
    );
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    const dictOpt0 = screen.getByTestId("step-choice-opt_ok");
    const dictOpt1 = screen.getByTestId("step-choice-opt_w1");
    const dictOpt2 = screen.getByTestId("step-choice-opt_w2");
    expect(dictOpt0.querySelector("span.h-6.w-6")?.textContent?.trim()).toBe("A");
    expect(dictOpt1.querySelector("span.h-6.w-6")?.textContent?.trim()).toBe("B");
    expect(dictOpt2.querySelector("span.h-6.w-6")?.textContent?.trim()).toBe("C");

    fireEvent.click(dictOpt0);
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    await waitFor(() => {
      expect(submitted).toHaveLength(2);
    });
    expect(submitted[1].answer).toBe("opt_ok");
  });

  it("suppresses static diagram_svg when visualizer_html is present and renders it when visualizer_html is empty", async () => {
    const bothSession = makeSession({ session_id: "sess_both" });
    const { rerender } = render(
      <StepScaffoldCard pathId="path_h_math" session={bothSession} />,
    );
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByTestId("step-scaffold-diagram-stage")).toBeInTheDocument();
    expect(screen.queryByTestId("step-scaffold-diagram-svg")).toBeNull();

    rerender(
      <StepScaffoldCard
        pathId="path_h_math"
        session={makeSession({
          session_id: "sess_static_only",
          visualizer_html: "",
        })}
      />,
    );
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.queryByTestId("step-scaffold-diagram-stage")).toBeNull();
    expect(screen.getByTestId("step-scaffold-diagram-svg")).toBeInTheDocument();
  });

  it("deduplicates toggle header when expanded (shows diagramStageTitle only) and shows conceptLabTitle via InlineMathText when collapsed", async () => {
    const origInnerWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      writable: true,
      value: 1280,
    });
    try {
      const session = makeSession({
        session_id: "sess_header_dedup",
        atlas_kc_id: "h_math.u07.t02.s2",
        visualizer_html:
          "<html><head><title>棱台截面积演示 $S_1$</title></head><body><div>Kit</div></body></html>",
      });
      render(<StepScaffoldCard pathId="path_h_math" session={session} />);
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });

      const toggle = screen.getByTestId("step-scaffold-diagram-toggle");
      expect(toggle).toHaveAttribute("aria-expanded", "true");
      expect(toggle.textContent).toContain("概念互动演示实验室");
      expect(toggle.textContent).not.toContain("棱台截面积演示");

      fireEvent.click(toggle);
      expect(toggle).toHaveAttribute("aria-expanded", "false");
      expect(toggle.textContent).toContain("概念互动演示：棱台截面积演示");
      expect(toggle.querySelectorAll(".katex").length).toBeGreaterThan(0);
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        writable: true,
        value: origInnerWidth,
      });
    }
  });
});
