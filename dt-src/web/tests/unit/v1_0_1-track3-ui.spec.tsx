import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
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
import { invalidateClientCache } from "@/lib/client-cache";
import {
  invalidateLLMOptionsCache,
  listLLMOptions,
  readCachedLLMOptions,
} from "@/lib/llm-options";
import {
  getSubjectDiagnosis,
  getSubjectsOverview,
  invalidateReviewOverviewCache,
  readCachedSubjectDiagnosis,
  readCachedSubjectsOverview,
  type SubjectDiagnosisResponse,
  type SubjectsOverviewResponse,
} from "@/features/review/transport/review-workbench-api";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";
import type { KnowledgeMapResponse } from "@/features/pedagogy/transport/knowledge-map-api";
import { ReviewSubjectDiagnosisPanel } from "@/features/review/components/ReviewSubjectDiagnosisPanel";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import type { StepScaffoldSessionResponse } from "@/lib/learning-api";
import MasteryPathPage from "@/app/(workspace)/learning/mastery/page";

const FORBIDDEN_INTERNAL_CODES_RE =
  /\b(?:M1|M2|M3|kaoyan_track|u_calc|u_linalg|u_prob|univ_stem|sub_kc_id|KST|BKT|FSRS|CBM|L0|L1|L2)\b/;

const mocks = vi.hoisted(() => ({
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn(),
  fetchCoreMemoryCard: vi.fn(),
  fetchUnitEnrichment: vi.fn(),
  fetchBridgeEnrichment: vi.fn(),
  fetchInternationalCatalog: vi.fn(),
  fetchInternationalWhiteboard: vi.fn(),
  learningLibrary: vi.fn(),
  readCachedLearningLibrary: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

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

vi.mock("@/features/whiteboard/transport/enrichment-api", async (orig) => {
  const actual =
    await orig<typeof import("@/features/whiteboard/transport/enrichment-api")>();
  return {
    ...actual,
    fetchUnitEnrichment: mocks.fetchUnitEnrichment,
    fetchBridgeEnrichment: mocks.fetchBridgeEnrichment,
    fetchInternationalCatalog: mocks.fetchInternationalCatalog,
    fetchInternationalWhiteboard: mocks.fetchInternationalWhiteboard,
  };
});

vi.mock("@/lib/learning-library", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-library")>();
  return {
    ...actual,
    learningLibrary: mocks.learningLibrary,
    readCachedLearningLibrary: mocks.readCachedLearningLibrary,
  };
});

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
  updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "local-owner" });
  window.localStorage.clear();
  invalidateClientCache("");
});

afterEach(() => {
  cleanup();
  updateRecoveryPrincipal(null);
  vi.restoreAllMocks();
});

describe("Lucern v1.0.1 Track 3 Frontend Suite", () => {
  it("1) KitLabIframe auto-resizes beyond 720px on lucern-kit-height, syncs lucern-theme, and WhiteboardSubtitleBar renders opus badge & playback speeds", async () => {
    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_kit_1",
      path_id: "path_j_math",
      kp_id: "j_math.u08.t09.s1",
      subject_id: "j_math",
      source_mode: "offline_compiled",
      total_frames: 1,
      estimated_minutes: 4,
      familiar_progress: 0.2,
      frames: [
        {
          frame_id: "f1",
          frame_index: 0,
          lesson_phase: "p1_hook",
          keypoint_zh: "勾股弦图面积证明",
          blocks: [
            {
              id: "kit_1",
              kind: "kit_lab",
              template_id: "math_geom_svg_v1",
              params: {},
              title: "赵爽弦图交互实验室",
              html: "<!doctype html><html><body><div>Kit Lab</div></body></html>",
            },
          ],
          narration: {
            tts_fallback_mode: "opus_pack",
            audio_url: "/api/mastery-paths/whiteboard-audio/j_math/clip1.opus",
            spoken_narration_zh: "请拖动直角三角形观察弦图面积恒等。",
            duration_ms: 4500,
            captions: [],
          },
        },
      ],
    };
    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);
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

    const addSpy = vi.spyOn(window, "addEventListener");
    render(
      <WhiteboardLectureStage
        pathId="path_j_math"
        kpId="j_math.u08.t09.s1"
        onEnterPractice={vi.fn()}
      />,
    );

    const iframe = (await screen.findByTestId(
      "wb-kit-lab-iframe",
    )) as HTMLIFrameElement;
    expect(iframe.className).not.toContain("max-h-[720px]");
    expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
    const nonceMatch = (iframe.getAttribute("srcdoc") ?? "").match(
      /<meta\s+name=["']lucern-kit-nonce["']\s+content=["']([0-9a-f]{32})["']/i,
    );
    const frameNonce = nonceMatch?.[1] ?? "";
    expect(frameNonce).toMatch(/^[0-9a-f]{32}$/);

    const contentWin = iframe.contentWindow;
    expect(contentWin).not.toBeNull();
    const postMsgSpy = vi.spyOn(contentWin!, "postMessage");
    fireEvent.load(iframe);
    expect(postMsgSpy).toHaveBeenCalledWith(
      expect.objectContaining({ type: "lucern-theme" }),
      "*",
    );

    await waitFor(() => {
      expect(
        addSpy.mock.calls.some(([type]) => type === "message"),
      ).toBe(true);
    });

    const initialHeight = screen.getByTestId("wb-kit-lab-iframe").style.height;
    expect(initialHeight).toBe("460px");
    // Spoofed or missing nonce MUST be rejected even when source === contentWin
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 980 },
          source: contentWin,
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "lucern-kit-height", height: 980, nonce: "0".repeat(32) },
          source: contentWin,
        }),
      );
    });
    expect(screen.getByTestId("wb-kit-lab-iframe").style.height).toBe(initialHeight);

    const msg1 = new MessageEvent("message", {
      data: { type: "lucern-kit-height", height: 980, nonce: frameNonce },
      source: contentWin,
    });
    act(() => {
      window.dispatchEvent(msg1);
    });
    await waitFor(() => {
      expect(screen.getByTestId("wb-kit-lab-iframe").style.height).toBe(
        "988px",
      );
    });

    fireEvent(
      window,
      new MessageEvent("message", {
        data: { type: "lucern-kit-height", height: 5000, nonce: frameNonce },
        source: contentWin,
      }),
    );
    await waitFor(() => {
      expect(screen.getByTestId("wb-kit-lab-iframe").style.height).toBe(
        "2400px",
      );
    });

    expect(screen.getByTestId("wb-opus-audio-badge")).toHaveTextContent(
      "离线真人语音就绪",
    );
    const rate085 = screen.getByTestId("wb-audio-rate-0.85");
    const rate125 = screen.getByTestId("wb-audio-rate-1.25");
    expect(screen.getByTestId("wb-audio-rate-1")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(rate125);
    expect(rate125).toHaveAttribute("aria-pressed", "true");
    expect(rate085).toHaveAttribute("aria-pressed", "false");
  });

  it("2) llm-options persists ONLY non-sensitive allowlisted fields to localStorage, reads synchronously on cold start, and clears on invalidate", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          active: {
            profile_id: "prof_1",
            model_id: "mod_1",
            secret_token: "SHOULD_NOT_PERSIST",
          },
          options: [
            {
              profile_id: "prof_1",
              model_id: "mod_1",
              profile_name: "Local Tutor",
              model_name: "Lucern-Tutor-7B",
              model: "lucern-tutor-7b",
              provider: "ollama",
              provider_label: "Ollama",
              supports_vision: false,
              is_active_default: true,
              api_key: "sk-sensitive-123",
              headers: { Authorization: "Bearer secret" },
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    await listLLMOptions({ force: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const listMatchingStorageKeys = (substr: string) => {
      const keys: string[] = [];
      for (let i = 0; i < window.localStorage.length; i += 1) {
        const k = window.localStorage.key(i);
        if (k && k.includes(substr)) keys.push(k);
      }
      return keys;
    };

    const storedKeys = listMatchingStorageKeys("lucern.llm_options.v1");
    expect(storedKeys.length).toBe(1);
    const storedRaw = window.localStorage.getItem(storedKeys[0]) ?? "";
    expect(storedRaw).toContain("Lucern-Tutor-7B");
    expect(storedRaw).not.toContain("sk-sensitive-123");
    expect(storedRaw).not.toContain("SHOULD_NOT_PERSIST");
    expect(storedRaw).not.toContain("Authorization");
    expect(storedRaw).not.toContain("api_key");

    // Simulate cold start where in-memory clientCache is empty
    invalidateClientCache("llm-options:list");
    const coldSnapshot = readCachedLLMOptions();
    expect(coldSnapshot).toBeDefined();
    expect(coldSnapshot?.options).toHaveLength(1);
    expect(coldSnapshot?.options[0]?.model_name).toBe("Lucern-Tutor-7B");

    invalidateLLMOptionsCache();
    expect(readCachedLLMOptions()).toBeUndefined();
    const afterClearKeys = listMatchingStorageKeys("lucern.llm_options.v1");
    expect(afterClearKeys).toHaveLength(0);
  });

  it("3) ThreeColPrerequisiteTree collapses generic focus reason, uses airy 3-col grid + pb-10, top metadata row, and loads unit enrichment + 177-bridge popover", async () => {
    mocks.fetchUnitEnrichment.mockResolvedValue({
      subject_id: "j_math",
      unit_id: "u01",
      boss_count: 3,
      unit_boss_problems: [
        {
          boss_id: "boss_1",
          unit_id: "u01",
          fused_sub_kc_ids: ["j_math.u01.t01.s1"],
          kaoyan_track: "",
          stem_zh: "已知 $a^2 + b^2 = 25$，求最大值。",
          title_zh: "勾股综合压轴",
        },
      ],
      source_slice_refs: [
        {
          sub_kc_id: "j_math.u01.t01.s1",
          book_id: "pep_j_math_8b",
          book_title: "人教版八年级下册",
          page_num: 24,
          chunk_id: "c_24",
          confidence: 0.95,
        },
      ],
    });
    mocks.fetchBridgeEnrichment.mockResolvedValue({
      edge_id: "j_math.u01.t01.s1->h_math.u01.t01.s1",
      local_subject_id: "j_math",
      local_sub_kc_id: "j_math.u01.t01.s1",
      local_name_zh: "二次根式",
      target_subject_id: "h_math",
      target_sub_kc_ids: ["h_math.u01.t01.s1"],
      target_names_zh: ["函数定义域"],
      relation: "代数变形迁移",
      bridge_hook_zh: "被开方数非负决定高中函数定义域边界 $\\sqrt{f(x)}$。",
      common_transfer_trap_zh: "忽略偶次根式内部的隐含非负约束。",
    });

    const baseData: KnowledgeMapResponse = {
      path_id: "path_j_math",
      source_kind: "stem_atlas_v2",
      subject_id: "j_math",
      title_zh: "初中数学",
      overall_mastery_pct: 25,
      state_summary: { verified: 1, learning: 1, review_due: 0, unseen: 2 },
      current_focus: {
        unit_id: "u01",
        topic_id: "t01",
        sub_kc_id: "j_math.u01.t01.s1",
        reason_zh: "当前正在学习的课题节点",
      },
      units: [
        {
          unit_id: "u01",
          order: 1,
          layer: 0,
          column_hint: 0,
          name_zh: "第一单元 二次根式",
          core_literacy_goals_zh: ["运算求解"],
          mandatory_experiments: [],
          prereq_units: [],
          successor_units: [],
          segment_counts: { verified: 1, learning: 1, review_due: 0, unseen: 2 },
          topics: [
            {
              topic_id: "t01",
              unit_id: "u01",
              title_zh: "二次根式的性质与化简",
              textbook_section: "16.1",
              est_minutes: 15,
              prereq_topic_ids: [],
              prereq_badge: "next_unlock",
              sub_kcs: [
                {
                  sub_kc_id: "j_math.u01.t01.s1",
                  name_zh: "算术平方根化简 $\\sqrt{x^2} = |x|$",
                  kp_type: "concept",
                  tier: "A",
                  est_minutes: 10,
                  raw_state: "practicing",
                  ui_state: "learning",
                  familiar_progress: 0.4,
                  prerequisite_ids: [],
                  priority_consolidate: false,
                  fire_implicitly_refreshed: false,
                  whiteboard_ready: true,
                  cross_subject_bridges: [
                    {
                      bridge_id: "b1",
                      source_kc_id: "j_math.u01.t01.s1",
                      target_subject_id: "h_math",
                      target_subject_name_zh: "高中数学",
                      target_kc_id: "h_math.u01.t01.s1",
                      target_kc_name_zh: "函数定义域",
                      relation_zh: "定义域迁移",
                    },
                  ],
                },
              ],
            },
          ],
        },
      ],
      star_map_edges: [],
      cross_subject_bridges: [],
    };

    const { rerender } = render(
      <ThreeColPrerequisiteTree data={baseData} pathId="path_j_math" />,
    );

    // Generic reason is collapsed
    expect(screen.queryByTestId("tree-focus-reason-banner")).toBeNull();

    // Outer pb-10, airy 3-col grid, and top metadata row
    const treeSection = screen.getByTestId("three-col-prereq-tree");
    expect(treeSection.className).toContain("pb-10");
    expect(screen.getByTestId("tree-topic-meta-t01")).toBeInTheDocument();
    expect(
      screen.getByTestId("tree-subkc-meta-j_math.u01.t01.s1"),
    ).toBeInTheDocument();

    // Unit enrichment chips expand boss & slices
    const bossToggle = await screen.findByTestId("tree-unit-boss-toggle");
    fireEvent.click(bossToggle);
    expect(screen.getByTestId("tree-unit-boss-list")).toHaveTextContent(
      "勾股综合压轴",
    );

    const slicesToggle = screen.getByTestId("tree-unit-slices-toggle");
    fireEvent.click(slicesToggle);
    expect(screen.getByTestId("tree-unit-slices-list")).toHaveTextContent(
      "人教版八年级下册",
    );

    // Bridge micro-lesson popover
    fireEvent.click(screen.getByTestId("tree-badge-bridge-j_math.u01.t01.s1"));
    const popover = await screen.findByTestId("tree-bridge-popover");
    expect(popover).toHaveTextContent("忽略偶次根式内部的隐含非负约束");

    // Non-generic focus reason renders with InlineMathText
    rerender(
      <ThreeColPrerequisiteTree
        data={{
          ...baseData,
          current_focus: {
            unit_id: "u01",
            topic_id: "t01",
            sub_kc_id: "j_math.u01.t01.s1",
            reason_zh: "先巩固条件 $x \\ge 0$ 的隐含范围",
          },
        }}
        pathId="path_j_math"
      />,
    );
    const reasonBanner = screen.getByTestId("tree-focus-reason-banner");
    expect(reasonBanner.querySelector(".katex")).not.toBeNull();
  });

  it("4) ReviewSubjectDiagnosisPanel renders immediately when getSubjectDiagnosis resolves while getPracticeHistory is still pending, and review-workbench-api persists/invalidates SWR", async () => {
    const diagPayload: SubjectDiagnosisResponse = {
      subject_id: "h_math",
      subject_name: "高中数学",
      grade_band: "high_school",
      days: 30,
      kpis: {
        covered_kcs: 5,
        total_kcs: 20,
        avg_mastery_pct: 64,
        avg_r_pct: 82,
        independent_accuracy_pct: 75,
        independent_graded: 8,
        due_count: 2,
        unresolved_mistakes: 1,
        leech_count: 0,
      },
      modules: [
        {
          module_id: "h_math.u01",
          name: "集合与函数",
          order: 1,
          total_kcs: 10,
          covered_kcs: 5,
          avg_mastery_pct: 64,
          due_count: 2,
          unresolved_mistakes: 1,
          evidence_counts: {
            independent: 4,
            pending: 1,
            hinted: 1,
            revealed: 0,
            unmastered: 4,
          },
          kcs: [],
        },
      ],
      top_misconceptions: [],
      prereq_root_causes: [],
    };
    const overviewPayload: SubjectsOverviewResponse = {
      timezone: "UTC",
      total_cards: 10,
      total_due: 2,
      total_overdue: 0,
      uncategorized_count: 0,
      backfill_pending: false,
      unavailable_workspaces: [],
      stem_groups: {},
      custom_subjects: [],
    };

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((input) => {
        const url = String(input);
        if (url.includes("/subjects/overview")) {
          return Promise.resolve(
            new Response(JSON.stringify(overviewPayload), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        }
        if (url.includes("/diagnosis")) {
          return Promise.resolve(
            new Response(JSON.stringify(diagPayload), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        }
        // Never-resolving promise for /practice/history to prove non-blocking render
        return new Promise<Response>(() => {});
      });

    await getSubjectsOverview({ workspaceId: "*", force: true });
    invalidateClientCache("review:");
    expect(readCachedSubjectsOverview({ workspaceId: "*" })).toEqual(
      overviewPayload,
    );

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="h_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    expect(
      await screen.findByTestId("diagnosis-kpi-mastery-value"),
    ).toHaveTextContent("64%");
    expect(
      screen.getByTestId("module-mastery-row-h_math.u01"),
    ).toBeInTheDocument();

    invalidateClientCache("review:");
    expect(
      readCachedSubjectDiagnosis("h_math", { days: 30, workspaceId: "*" }),
    ).toEqual(diagPayload);

    invalidateReviewOverviewCache();
    expect(readCachedSubjectsOverview({ workspaceId: "*" })).toBeUndefined();
    expect(
      readCachedSubjectDiagnosis("h_math", { days: 30, workspaceId: "*" }),
    ).toBeUndefined();
    expect(fetchSpy).toHaveBeenCalled();
  });

  it("5) StepScaffoldCard renders collapsed Kaoyan multi-method drawer + Step-0 hint bar without internal codes, and MasteryPage deduplicates atlas_subject_id & browses international catalog", async () => {
    const kaoyanSession: StepScaffoldSessionResponse = {
      session_id: "sess_ky_1",
      path_id: "path_u_calc",
      problem_id: "prob_ky_1",
      atlas_kc_id: "u_calc.u01.t01.s1",
      subject_id: "u_calc",
      unit_id: "u_calc.u01",
      kc_name_zh: "洛必达法则与泰勒展开",
      mode: "L1",
      phase: "p4_l1_scaffold",
      discipline_family: "math",
      mastery_tier: "practiced_assisted",
      stem_zh: "求极限 $\\lim_{x \\to 0} \\frac{\\sin x - x}{x^3}$。",
      stem_en: "Evaluate the limit.",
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
          prompt_zh: "写出最终极限值",
          prompt_en: "Write the limit",
          answer_type: "symbolic",
          options: [],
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
      visualizer_engine: "",
      visualizer_template_id: "",
      kaoyan_enrichment: {
        kc_id: "u_calc.u01.t01.s1",
        traps: [
          {
            item_id: "trap_1",
            distractors: [
              {
                expr: "0",
                misconception_code: "partial_equiv",
                trap_diagnosis_zh: "分子加减项不能直接套用等价无穷小。",
              },
            ],
            trap_takeaway_zh: "使用等价无穷小替换时，加减项不能直接局部替换。",
          },
        ],
        step0_trees: [
          {
            item_id: "s0_1",
            step0_visual_signal_zh: "看到 $\\sin x - x$ 与 $x^3$ 同阶",
            decision_branches: [
              {
                route_name_zh: "三阶泰勒展开",
                trigger_condition_zh: "分子出现相消项",
                is_optimal: true,
                outcome_zh: "一步直达",
              },
            ],
            chosen_route_zh: "优先三阶泰勒展开",
          },
        ],
        multi_method_cards: [
          {
            card_id: "mm_1",
            standard_method_zh: "连续两次洛必达求导。",
            fast_shortcut_zh: "泰勒展开 $\\sin x = x - \\frac{x^3}{6} + o(x^3)$，秒得 $-\\frac{1}{6}$。",
            counterexample_elimination_zh: "取 $x=0.1$ 估算符号必为负。",
            applicability_boundary_zh: "仅在 $x \\to 0$ 局部成立。",
          },
        ],
        trap_count: 1,
        step0_count: 1,
        multi_method_count: 1,
      },
    };

    const { container, unmount } = render(
      <StepScaffoldCard pathId="path_u_calc" session={kaoyanSession} />,
    );

    expect(screen.getByTestId("step-kaoyan-step0-hint-bar")).toBeInTheDocument();
    expect(screen.getByTestId("step-kaoyan-trap-alert")).toHaveTextContent(
      "等价无穷小",
    );
    expect(screen.queryByTestId("step-kaoyan-multi-method-panel")).toBeNull();
    expect(container.textContent ?? "").not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);

    fireEvent.click(screen.getByTestId("step-kaoyan-multi-method-toggle"));
    const panel = screen.getByTestId("step-kaoyan-multi-method-panel");
    expect(panel).toHaveTextContent("连续两次洛必达求导");
    expect(panel).toHaveTextContent("取");
    expect(container.textContent ?? "").not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);
    unmount();

    // MasteryPage dedup & international catalog tab
    mocks.readCachedLearningLibrary.mockReturnValue(undefined);
    mocks.learningLibrary.mockResolvedValue({
      items: [
        {
          path_id: "legacy_h_math_70",
          name: "高中数学",
          atlas_subject_id: "h_math",
          metadata: { status: "active", goal: "高中数学", description: "" },
          map: { counts: { mastered: 0, learning: 0, new: 70, total: 70 }, modules: [] },
          session_count: 0,
          updated_at: 100,
          sources: [],
          reviews: [],
          learner_profile: null,
          next: {},
          path_revision: 1,
        },
        {
          path_id: "full_h_math_206",
          name: "高中数学",
          atlas_subject_id: "h_math",
          metadata: { status: "active", goal: "高中数学", description: "" },
          map: { counts: { mastered: 5, learning: 1, new: 200, total: 206 }, modules: [] },
          session_count: 2,
          updated_at: 200,
          sources: [],
          reviews: [],
          learner_profile: null,
          next: {},
          path_revision: 2,
        },
        {
          path_id: "new_unstarted", name: "概率入门",
          metadata: { status: "active", goal: "随机变量与分布", description: "" },
          map: { counts: { mastered: 0, learning: 0, new: 14, total: 14 }, modules: [] },
          session_count: 0, updated_at: 500, sources: [], reviews: [],
          learner_profile: null, next: {}, path_revision: 1,
        },
      ],
      unavailable_workspaces: [],
      can_create: true,
    });
    mocks.fetchInternationalCatalog.mockResolvedValue({
      total_courses: 1,
      total_kcs: 1,
      courses: [
        {
          course_id: "intl_ap_calc_bc",
          course_en: "AP Calculus BC",
          course_zh: "AP 微积分 BC",
          license: "Apache-2.0",
          kc_count: 68,
          kcs: [
            {
              kc_id: "intl_ap_calc_bc.u01.t01.s1",
              unit_id: "u01",
              unit_en: "Limits",
              unit_zh: "极限",
              kc_en: "Epsilon-Delta Definition",
              kc_zh: "ε-δ 语言定义",
              license: "Apache-2.0",
              has_whiteboard: true,
              has_diagram: false,
              has_feynman: true,
              has_problem: true,
            },
          ],
        },
      ],
    });

    render(<MasteryPathPage />);
    expect(
      await screen.findByTestId("course-hub-card-full_h_math_206"),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId("course-hub-card-legacy_h_math_70"),
    ).toBeNull();

    // P1-14: the newest unstarted import cannot outrank real study activity.
    expect(screen.getByRole("heading", { name: "正在学习" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "可选课程" })).toBeVisible();
    expect(screen.getByTestId("course-hub-lesson-full_h_math_206")).toHaveAttribute("data-primary-course", "true");
    expect(screen.getByTestId("course-hub-lesson-new_unstarted")).not.toHaveAttribute("data-primary-course");
    expect(screen.getByTestId("course-hub-card-new_unstarted")).not.toHaveTextContent("0%");

    expect(screen.queryByTestId("course-hub-filter-international")).toBeNull();
    expect(screen.queryByTestId("intl-course-card-intl_ap_calc_bc")).toBeNull();
    expect(mocks.fetchInternationalCatalog).not.toHaveBeenCalled();
  });

  it("6) cold-boot catalog waits for a verified local owner before persisting and invalidates on a user switch", async () => {
    vi.resetModules();
    const { fetchAuthStatus } = await import("@/lib/auth");
    const { listLLMOptions, readCachedLLMOptions } = await import("@/lib/llm-options");
    const { MODEL_CATALOG_INVALIDATED } = await import("@/lib/model-catalog-events");
    const { recoveryPrincipal, recoveryPrincipalVersion } = await import(
      "@/lib/recovery-principal"
    );

    const { principalStorageKey } = await import("@/lib/principal-storage");
    expect(recoveryPrincipalVersion()).toBe(0);
    expect(recoveryPrincipal()).toBeNull();

    const invalidatedSpy = vi.fn();
    window.addEventListener(MODEL_CATALOG_INVALIDATED, invalidatedSpy);

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof Request ? input.url : String(input);
      if (url.includes("/api/settings/llm-options")) {
        return new Response(
          JSON.stringify({
            active: { profile_id: "prof_1", model_id: "mod_1" },
            options: [
              {
                profile_id: "prof_1",
                model_id: "mod_1",
                profile_name: "Local Tutor",
                model_name: "Lucern-Tutor-7B",
                model: "lucern-tutor-7b",
                provider: "ollama",
                is_active_default: true,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/auth/status")) {
        return new Response(
          JSON.stringify({ enabled: false, authenticated: true, user_id: "owner_1" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    await listLLMOptions({ force: true });
    // Unowned local responses must never be written to a shared key.
    expect(window.localStorage.getItem("lucern.llm_options.v1::single-user")).toBeNull();
    expect(principalStorageKey("lucern.llm_options.v1")).toBeNull();

    const status = await fetchAuthStatus({ force: true });
    expect(status?.enabled).toBe(false);
    expect(recoveryPrincipal()).toBe("local:owner_1");
    expect(recoveryPrincipalVersion()).toBe(1);
    expect(invalidatedSpy).not.toHaveBeenCalled();
    await listLLMOptions({ force: true });
    const ownerKey = principalStorageKey("lucern.llm_options.v1")!;
    expect(ownerKey).toContain("::local:owner_1::workspace:");
    expect(window.localStorage.getItem(ownerKey)).toContain(
      "Lucern-Tutor-7B",
    );
    expect(readCachedLLMOptions()?.options[0]?.model_name).toBe("Lucern-Tutor-7B");

    // Cross-principal transition (single-user -> user:acct_2) MUST still invalidate
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({ enabled: true, authenticated: true, user_id: "acct_2" }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    await fetchAuthStatus({ force: true });
    expect(recoveryPrincipal()).toBe("user:acct_2");
    expect(invalidatedSpy).toHaveBeenCalledTimes(1);
    expect(window.localStorage.getItem(ownerKey)).toBeNull();
    expect(readCachedLLMOptions()).toBeUndefined();

    window.removeEventListener(MODEL_CATALOG_INVALIDATED, invalidatedSpy);
  });
});
