import fs from "node:fs";
import path from "node:path";
import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import enApp from "@/locales/en/app.json";
import zhApp from "@/locales/zh/app.json";
import { InlineMathText, safeMathSlice } from "@/shared/ui/InlineMathText";
import { plainTextPreview } from "@/lib/chat-outline";
import { formatReadableKcLabel } from "@/lib/kc-labels";
import type { StepScaffoldSessionResponse } from "@/lib/learning-api";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { ChapterBossCheckpointModal } from "@/components/space/learning/ChapterBossCheckpointModal";
import { LearnerProfileCard } from "@/components/space/learning/LearnerProfileCard";
import { SessionCamp } from "@/components/space/learning/SessionCamp";
import { StemAtlasCatalogPanel } from "@/features/pedagogy/components/StemAtlasCatalogPanel";
import { AdaptivePlacementDialog } from "@/features/pedagogy/components/AdaptivePlacementDialog";
import { LearningShell } from "@/components/learning/LearningShell";
import { ReviewScopeTree } from "@/features/review/components/ReviewScopeTree";
import { TodayReviewTab } from "@/features/review/components/TodayReviewTab";
import { ReviewSubjectDiagnosisPanel } from "@/features/review/components/ReviewSubjectDiagnosisPanel";
import { DiagnosisRadarChart } from "@/features/review/components/DiagnosisRadarChart";
import { OverconfidentBlindSpotsCard } from "@/features/review/components/OverconfidentBlindSpotsCard";
import { TaxonomyKcPicker } from "@/features/review/components/TaxonomyKcPicker";
import { CockpitClosedLoopBar } from "@/components/learning/CockpitClosedLoopBar";
import { WorkedExampleLadderCard } from "@/components/learning/practice/WorkedExampleLadderCard";
import { PracticeCompletion } from "@/components/learning/practice/session/PracticeCompletion";
import * as closedLoopApi from "@/lib/closed-loop-api";
import * as stemAtlasApi from "@/features/pedagogy/transport/stem-atlas-api";
import { EMPTY_REVIEW_SCOPE } from "@/features/review/model/review-scope";
import * as workbenchApi from "@/features/review/transport/review-workbench-api";
import * as workspaceScope from "@/lib/workspace-scope";

const navMocks = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: navMocks.push, replace: navMocks.replace }),
  usePathname: () => "/learning",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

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
  vi.restoreAllMocks();
  navMocks.push.mockReset();
  navMocks.replace.mockReset();
});

function walkCodeFiles(dir: string, out: string[] = []): string[] {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    if (ent.name === "node_modules" || ent.name === ".next" || ent.name === "dist") continue;
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) walkCodeFiles(full, out);
    else if (/\.(ts|tsx)$/.test(ent.name)) out.push(full);
  }
  return out;
}

describe("Phase 4.5 Batch A Frontend Guards", () => {
  it("renders spaced inline math without breaking odd currency spans or code/escaped dollars", () => {
    const cases: Array<{ text: string; minKatex: number; expectRawDollar?: string }> = [
      { text: "角度 $ \\alpha $ 满足条件", minKatex: 1 },
      { text: "在矩形 $ ABCD $ 中", minKatex: 1 },
      { text: "已知 $ \\angle BAC = 90^\\circ $", minKatex: 1 },
      { text: "常数项为 $ 0 $", minKatex: 1 },
      { text: "通项为 $ 4n $ 的数列", minKatex: 1 },
      { text: "比例为 $ 3:1 $", minKatex: 1 },
      { text: "区间 $ [20, 40] $ 内", minKatex: 1 },
      { text: "占比为 $ 40\\% $ 与 $ 20 \\% $", minKatex: 2 },
      { text: "集合 $ \\{1, 3\\} $ 的子集", minKatex: 1 },
      { text: "导数符号 $ 3' $", minKatex: 1 },
      {
        text: "轻绳滑轮系统中，一端悬挂质量为 $1 kg$ 的物体，另一端悬挂另一质量为 $1 kg$ 的物体",
        minKatex: 2,
      },
      { text: "若 $5 g$ 的物体", minKatex: 1 },
      { text: "体积 $ 30 cm $", minKatex: 1 },
      { text: "物质的量 $2 mol$ 与压强 $10 kPa$", minKatex: 2 },
      { text: "$ （2） $", minKatex: 1 },
      { text: "Tight $5 g$ and $ 5 g $", minKatex: 2 },
      { text: "Mass $5 kg$ is $ m = 5 $", minKatex: 2 },
      { text: "Cjk inside $ 这不是公式 $ vs $ x = 1 $", minKatex: 1, expectRawDollar: "$ 这不是公式 $" },
      { text: "Price is $100 and solve $ x = 5 $", minKatex: 1, expectRawDollar: "$100" },
      { text: "Save $50 on $ \\alpha + \\beta $", minKatex: 1, expectRawDollar: "$50" },
      { text: "$800 到 $199", minKatex: 0, expectRawDollar: "$800 到 $199" },
      { text: "原价 $ 100 现价 $ 80", minKatex: 0, expectRawDollar: "原价 $ 100 现价 $ 80" },
      { text: "Cost is \\$50", minKatex: 0, expectRawDollar: "$50" },
      { text: "Run `echo $a and $b` in shell", minKatex: 0, expectRawDollar: "$a" },
    ];

    for (const item of cases) {
      const { container, unmount } = render(<InlineMathText text={item.text} />);
      expect(container.querySelectorAll(".katex").length, item.text).toBeGreaterThanOrEqual(
        item.minKatex,
      );
      expect(container.querySelectorAll(".katex-error").length, item.text).toBe(0);
      if (item.minKatex > 0) {
        expect(container.textContent).not.toContain("$ x = 5 $");
        expect(container.textContent).not.toContain("$ ABCD $");
      } else {
        expect(container.querySelectorAll(".katex").length, item.text).toBe(0);
      }
      if (item.expectRawDollar) {
        expect(container.textContent).toContain(item.expectRawDollar);
      }
      unmount();
    }

    const { container: massContainer, unmount: unmountMass } = render(
      <InlineMathText text="Mass $5 kg$ is $ m = 5 $" />,
    );
    expect(massContainer.querySelectorAll(".katex")).toHaveLength(2);
    expect(
      Array.from(massContainer.querySelectorAll(".katex")).map((el) => el.textContent),
    ).not.toContain("is");
    unmountMass();

    const { container: cjkVsContainer, unmount: unmountCjkVs } = render(
      <InlineMathText text="Cjk inside $ 这不是公式 $ vs $ x = 1 $" />,
    );
    expect(cjkVsContainer.querySelectorAll(".katex")).toHaveLength(1);
    expect(cjkVsContainer.textContent).toContain("$ 这不是公式 $ vs");
    expect(
      Array.from(cjkVsContainer.querySelectorAll(".katex")).map((el) => el.textContent),
    ).not.toContain("vs");
    unmountCjkVs();
  });

  it("safeMathSlice never bisects $...$ or $$...$$ formulas and keeps plainTextPreview clean", () => {
    // Extends <=24 chars to close active formula
    expect(safeMathSlice("求 $x^2 + 2x + 1 = 0$ 的解", 10)).toBe("求 $x^2 + 2x + 1 = 0$");
    // Backs off before opening $ when closing $ is >24 chars away
    const longMath = "求 $\\frac{1}{2} + \\frac{1}{3} + \\frac{1}{4} + \\frac{1}{5} + \\frac{1}{6}$ 的解";
    expect(safeMathSlice(longMath, 15)).toBe("求");
    // Extends display math <=24 chars
    expect(safeMathSlice("Compute $$\\int_0^1 x^2 dx$$ now", 15)).toBe(
      "Compute $$\\int_0^1 x^2 dx$$",
    );
    // Currency stays intact
    expect(safeMathSlice("Price is $100 and more text", 16)).toBe("Price is $100 an");
    // plainTextPreview does not leave dangling open $
    const preview = plainTextPreview("Calculate $x^2 + 2x + 1 = 0$ in full detail", 16);
    expect(preview.endsWith("…")).toBe(true);
    expect((preview.match(/\$/g) || []).length % 2).toBe(0);
  });

  it("formats v2 Sub-KC IDs and subject IDs without truncating to S2 or leaking h_math", () => {
    const zhT = (k: string) => (k === "kc.lecturePoint" ? "精讲要点" : k);
    const enT = (k: string) => (k === "kc.lecturePoint" ? "Lecture Key Point" : k);

    expect(formatReadableKcLabel("j_math.u06.t04.s2", zhT)).toBe("初中数学 · 第6单元");
    expect(formatReadableKcLabel("j_math.u06.t04.s2", enT)).toBe(
      "Junior High Mathematics · Unit 6",
    );
    expect(formatReadableKcLabel("h_math", zhT)).toBe("高中数学");
    expect(formatReadableKcLabel("h_math", enT)).toBe("Senior High Mathematics");
    expect(formatReadableKcLabel("j_math.u06.t04.s2", zhT)).not.toBe("S2");
  });

  it("static guard: forbids single-arg scopedUrl(masteryTopicRoute(singleArg), ...) nesting", () => {
    const webRoot = path.resolve(__dirname, "..");
    const roots = ["app", "components", "features", "hooks", "lib", "shared"].map((d) =>
      path.join(webRoot, d),
    );
    const badCalls: string[] = [];
    const callRe = /scopedUrl\(\s*masteryTopicRoute\(([^)]*)\)/g;

    for (const root of roots) {
      if (!fs.existsSync(root)) continue;
      for (const file of walkCodeFiles(root)) {
        const src = fs.readFileSync(file, "utf8");
        let match: RegExpExecArray | null;
        callRe.lastIndex = 0;
        while ((match = callRe.exec(src)) !== null) {
          const args = match[1].split(",").map((s) => s.trim());
          if (args.length < 2 || (args[1] !== '""' && args[1] !== "''")) {
            badCalls.push(`${path.relative(webRoot, file)}: ${match[0]}`);
          }
        }
      }
    }
    expect(badCalls).toEqual([]);
  });

  it("handles cross-workspace STEM Continue link via selectWorkspace without 404", () => {
    vi.spyOn(workspaceScope, "activeWorkspaceId").mockReturnValue("ws_current");
    const selectSpy = vi
      .spyOn(workspaceScope, "selectWorkspace")
      .mockResolvedValue(undefined);

    render(
      <StemAtlasCatalogPanel
        existingTopics={[
          {
            path_id: "stem_h_math_other",
            name: "高中数学",
            content_workspace_id: "ws_other",
            metadata: { status: "active", goal: "高中数学" },
            atlas_subject_id: "h_math",
            map: {
              name: "高中数学",
              counts: { mastered: 0, learning: 1, new: 10, total: 11 },
              due_reviews: 0,
              complete: false,
              modules: [],
            },
            reviews: [],
            sources: [],
            updated_at: 100,
          } as never,
        ]}
      />,
    );

    const link = screen.getByTestId("stem-subject-continue-h_math");
    expect(link).toHaveAttribute(
      "href",
      "/learning/mastery/stem_h_math_other?dt_workspace=ws_other",
    );
    fireEvent.click(link);
    expect(selectSpy).toHaveBeenCalledWith(
      "ws_other",
      "/learning/mastery/stem_h_math_other",
    );
  });

  it("StepScaffoldCard hides title = formulas while solving, restores on complete, and renders Kit v2 + sanitized diagram_svg", async () => {
    const baseSession: StepScaffoldSessionResponse = {
      session_id: "sess_kit_1",
      path_id: "path_h_math",
      problem_id: "prob_1",
      atlas_kc_id: "h_math.u07.t02.s2",
      subject_id: "h_math",
      unit_id: "u07",
      kc_name_zh: "台体体积公式（$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$）",
      mode: "L1",
      phase: "p4_l1_scaffold",
      discipline_family: "math",
      mastery_tier: "practiced_assisted",
      stem_zh: "已知正四棱台上下底面积，求体积 $ V $。",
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
        "<html><head><title>棱台截面积演示</title></head><body><div id='kit'>Kit v2</div></body></html>",
      diagram_svg:
        '<svg viewBox="0 0 360 220" role="img" aria-label="Frustum"><script>alert(1)</script><polygon points="80,180 280,180 230,50 130,50" fill="none" stroke="currentColor" /></svg>',
    };

    const origInnerWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      writable: true,
      value: 1280,
    });
    try {
      const { rerender, unmount } = render(
        <StepScaffoldCard pathId="path_h_math" session={baseSession} />,
      );

      // Title strips `=` formula while solving
      const title = screen.getByTestId("step-scaffold-title");
      expect(title.textContent).toContain("台体体积公式");
      expect(title.textContent).not.toContain("S_1");

      // G7 displays the interactive kit in preference to a duplicate static figure.
      expect(screen.queryByTestId("step-scaffold-diagram-svg")).toBeNull();

      // Desktop Tier S starts expanded. Only the collapsed toggle repeats the kit title.
      expect(screen.getByTestId("step-scaffold-diagram-stage")).toBeInTheDocument();
      const toggle = screen.getByTestId("step-scaffold-diagram-toggle");
      expect(toggle).toHaveAttribute("aria-expanded", "true");
      expect(toggle.textContent).toContain("概念互动演示实验室");
      expect(toggle.textContent).not.toContain("棱台截面积演示");
      const iframe = screen.getByTestId("step-scaffold-visualizer-iframe");
      expect(iframe).toHaveAttribute("sandbox", "allow-scripts");

      // Click toggle -> collapses Tier 2 iframe
      fireEvent.click(toggle);
      expect(toggle).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByTestId("step-scaffold-visualizer-iframe")).toBeNull();

      expect(toggle.textContent).toContain("概念互动演示：棱台截面积演示");

      // Without a kit, the static fallback must still be sanitized.
      rerender(
        <StepScaffoldCard
          pathId="path_h_math"
          session={{ ...baseSession, session_id: "sess_static", visualizer_html: "" }}
        />,
      );
      expect(screen.queryByTestId("step-scaffold-diagram-stage")).toBeNull();
      const svgWrap = await screen.findByTestId("step-scaffold-diagram-svg");
      expect(svgWrap).toBeInTheDocument();
      expect(svgWrap.innerHTML).toContain("<polygon");
      expect(svgWrap.innerHTML).not.toContain("<script");

      // Switching to a non-Tier-S session resets Tier 2 to collapsed and hides Tier 1 when diagram_svg is empty
      rerender(
        <StepScaffoldCard
          pathId="path_h_math"
          session={{
            ...baseSession,
            session_id: "sess_kit_2",
            atlas_kc_id: "h_math.u01.t01.s1",
            unit_id: "u01",
            visualizer_template_id: "ucalc_eps_delta_v1",
            diagram_svg: "",
          }}
        />,
      );
      expect(screen.queryByTestId("step-scaffold-diagram-svg")).toBeNull();
      expect(screen.getByTestId("step-scaffold-diagram-toggle")).toHaveAttribute(
        "aria-expanded",
        "false",
      );

      // Completed session restores full title formula
      rerender(
        <StepScaffoldCard
          pathId="path_h_math"
          session={{ ...baseSession, completed: true }}
        />,
      );
      expect(screen.getByTestId("step-scaffold-title").textContent).toContain("台体体积公式");
      expect(screen.getByTestId("step-scaffold-title").querySelectorAll(".katex").length).toBeGreaterThan(0);
      unmount();

      // Mobile (<768px) Tier S defaults to collapsed
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        writable: true,
        value: 390,
      });
      await act(async () => {
        render(<StepScaffoldCard pathId="path_h_math" session={baseSession} />);
      });
      expect(screen.getByTestId("step-scaffold-diagram-toggle")).toHaveAttribute(
        "aria-expanded",
        "false",
      );
      expect(screen.queryByTestId("step-scaffold-visualizer-iframe")).toBeNull();
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        writable: true,
        value: origInnerWidth,
      });
    }
  });

  it("ChapterBossCheckpointModal uses Portal Dialog, 1-question stepper, 1-4/A-D hotkeys, and pretest copy", async () => {
    vi.spyOn(closedLoopApi, "startChapterCheckpoint").mockResolvedValue({
      checkpoint_id: "chk_pre_1",
      path_id: "path_1",
      module_id: "u01",
      module_name: "第一单元",
      mode: "pretest",
      time_limit_sec: 180,
      verifiable: true,
      questions: [
        {
          item_id: "pq1",
          kc_id: "k1",
          kc_name: "概念 $A$",
          question: "第 1 题内容",
          question_type: "choice",
          options: { A: "甲", B: "乙", C: "丙", D: "丁" },
          is_unseen_transfer: false,
        },
        {
          item_id: "pq2",
          kc_id: "k2",
          kc_name: "概念 $B$",
          question: "第 2 题内容",
          question_type: "choice",
          options: { A: "1", B: "2" },
          is_unseen_transfer: false,
        },
      ],
    } as never);
    const submitSpy = vi
      .spyOn(closedLoopApi, "submitChapterCheckpoint")
      .mockResolvedValue({
        checkpoint_id: "chk_pre_1",
        mode: "pretest",
        verifiable: true,
        passed: true,
        score_earned: 2,
        score_total: 2,
        score_pct: 100,
        queued_phase1_count: 0,
        feedback_summary: "基线完成",
        results: [],
      } as never);

    render(
      <ChapterBossCheckpointModal
        pathId="path_1"
        moduleId="u01"
        moduleName="第一单元"
        mode="pretest"
        onClose={vi.fn()}
      />,
    );

    const q1Card = await screen.findByTestId("boss-question-1");
    expect(q1Card).toBeInTheDocument();
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog.textContent).not.toContain("4/5 题");
    expect(dialog.textContent).not.toContain("金章");

    // 1 question per screen
    expect(screen.queryByTestId("boss-question-2")).toBeNull();

    // Hotkey `2` selects option B on q1
    await waitFor(() => {
      fireEvent.keyDown(window, { key: "2" });
      expect(q1Card.querySelector("button.border-primary")?.textContent).toContain("B.");
    });
    // Step to q2 via dot
    fireEvent.click(screen.getByTestId("boss-step-dot-2"));
    expect(screen.getByTestId("boss-question-2")).toBeInTheDocument();
    // Hotkey `A` selects option A on q2
    fireEvent.keyDown(window, { key: "a" });

    fireEvent.click(screen.getByTestId("chapter-boss-submit-btn"));
    await waitFor(() =>
      expect(submitSpy).toHaveBeenCalledWith(
        "chk_pre_1",
        expect.objectContaining({ answers: { pq1: "B", pq2: "A" } }),
      ),
    );
  });

  it("LearnerProfileCard removes lg:max-h-[54%] & collapses extraRows; SessionCamp removes animate-pulse", () => {
    const { container, unmount } = render(
      <>
        <LearnerProfileCard
          profile={{
            prior_knowledge: "基础薄弱",
            target_level: "冲击高分",
            time_budget: "每天 30 分钟",
            teaching_strategy: "teach_first",
            preferences: "多举生活例子",
            notes: "易错符号",
            updated_at: 1700000000,
          }}
        />
        <SessionCamp
          pathId="path_1"
          loading={false}
          zh
          sessions={[
            {
              session_id: "s1",
              title: "进行中会话",
              status: "running",
              active_turn_id: "t1",
              message_count: 2,
              updated_at: 1700000000,
            } as never,
          ]}
        />
      </>,
    );

    const profileCard = screen.getByTestId("learner-profile-card");
    expect(profileCard.className).not.toContain("lg:max-h-[54%]");
    const extraDetails = screen.getByTestId("learner-profile-extra-details");
    expect(extraDetails.hasAttribute("open")).toBe(false);
    expect(container.querySelectorAll(".animate-pulse").length).toBe(0);
  });

  it("ReviewScopeTree & ReviewSubjectDiagnosisPanel & missing InlineMathText wrappers render clean labels and KaTeX", async () => {
    vi.spyOn(workbenchApi, "getSubjectDiagnosis").mockResolvedValue({
      subject_id: "h_math",
      subject_name: "",
      grade_band: "high_school",
      days: 30,
      kpis: {
        covered_kcs: 3,
        total_kcs: 10,
        avg_mastery_pct: 91,
        avg_r_pct: 82,
        independent_accuracy_pct: 80,
        independent_graded: 5,
        due_count: 0,
        unresolved_mistakes: 1,
        leech_count: 0,
      },
      modules: [
        {
          module_id: "h_math.u01",
          name: "函数与导数",
          order: 1,
          total_kcs: 5,
          covered_kcs: 3,
          avg_mastery_pct: 91,
          due_count: 0,
          unresolved_mistakes: 1,
          evidence_counts: { independent: 3, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
          kcs: [
            {
              kc_id: "h_math.u01.t01.s1",
              name: "导数定义 $f'(x)$",
              module_id: "h_math.u01",
              bkt_p_known: 0.91,
              retrievability: 0.88,
              epistemic_tier: "mastered_fresh",
              card_count: 2,
              due_count: 0,
              unresolved_mistakes: 0,
              verified_attempts: 3,
              roi_score: 0.2,
              fire_implicit_credited: false,
              fire_last_credited_at: null,
              fire_consecutive_implicit: 0,
            },
          ],
        },
      ],
      top_misconceptions: [],
      prereq_root_causes: [],
    });
    vi.spyOn(workbenchApi, "getPracticeHistory").mockResolvedValue({
      items: [],
      session_runs: [],
      next_cursor: null,
      has_more: false,
      unavailable_workspaces: [],
    });

    const { container, unmount } = render(
      <>
        <ReviewScopeTree
          overview={{
            timezone: "UTC",
            total_cards: 15,
            total_due: 0,
            total_overdue: 0,
            uncategorized_count: 0,
            backfill_pending: false,
            unavailable_workspaces: [],
            stem_groups: {
              junior_high: [
                {
                  subject_id: "j_math",
                  grade_band: "junior_high",
                  track: "stem",
                  name: "j_math",
                  activated: false,
                  linked_path_id: "",
                  content_workspace_id: "",
                  total_kcs: 10,
                  covered_kcs: 0,
                  total_cards: 0,
                  due_count: 0,
                  overdue_count: 0,
                  unresolved_mistakes: 0,
                  leech_count: 0,
                  avg_mastery_pct: null,
                  avg_retrievability_pct: null,
                  modules: [],
                },
              ],
              high_school: [
                {
                  subject_id: "h_math",
                  grade_band: "high_school",
                  track: "stem",
                  name: "",
                  activated: true,
                  linked_path_id: "p_hm",
                  content_workspace_id: "",
                  total_kcs: 10,
                  covered_kcs: 3,
                  total_cards: 15,
                  due_count: 0,
                  overdue_count: 0,
                  unresolved_mistakes: 1,
                  leech_count: 0,
                  avg_mastery_pct: 91,
                  avg_retrievability_pct: 82,
                  modules: [],
                },
              ],
              university: [],
            },
            custom_subjects: [],
          }}
          scope={EMPTY_REVIEW_SCOPE}
          onSelectOverview={vi.fn()}
          onSelectSubject={vi.fn()}
          onSelectModule={vi.fn()}
          onSelectUncategorized={vi.fn()}
        />
        <ReviewSubjectDiagnosisPanel
          subjectId="h_math"
          workspaceId="*"
          overview={null}
          onStartTargeted={vi.fn()}
          onInspectEntry={vi.fn()}
          onOpenExport={vi.fn()}
        />
        <DiagnosisRadarChart
          modules={[
            {
              module_id: "m1",
              name: "模块一",
              order: 1,
              total_kcs: 8,
              covered_kcs: 5,
              avg_mastery_pct: 62,
              due_count: 0,
              unresolved_mistakes: 0,
              evidence_counts: { independent: 3, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
              kcs: [],
            },
          ]}
          selectedModuleId={null}
          onSelectModule={vi.fn()}
        />
        <TodayReviewTab
          scope="*"
          workspaces={[]}
          summary={{
            total: 1,
            mistakes: 0,
            due: 0,
            overdue: 0,
            reviewed_today: 0,
            next_due_at: null,
            day_end: 100,
            timezone: "UTC",
            daily_budget: 20,
          }}
          unifiedQueue={{
            total_due: 1,
            daily_budget: 20,
            estimated_minutes: 5,
            breakdown: { practice: 0, mastery: 1, sprint: 0 },
            items: [{ id: "u1", kind: "mastery", title: "解 $x^2=4$", href: "/learning/mastery/p1", priority: 1 } as never],
            kc_mastery_summary: [
              { kc_id: "j_math.u06.t04.s2", label: "角 $ \\alpha $ 与全等", p_mastery: 0.65, status: "in_progress" } as never,
            ],
          }}
          stagedInbox={null}
          visibleStagedItems={[]}
          visibleAutoEnqueuedItems={[]}
          stagedBusy={null}
          reminderPrefs={null}
          reminderTimeDraft="20:00"
          setReminderTimeDraft={vi.fn()}
          reminderOpen={false}
          setReminderOpen={vi.fn()}
          reminderBusy={false}
          onSaveReminder={vi.fn()}
          onSyncReminderCalendar={vi.fn()}
          targetOpen={false}
          onToggleTarget={vi.fn()}
          examDateDraft=""
          setExamDateDraft={vi.fn()}
          budgetDraft={20}
          setBudgetDraft={vi.fn()}
          newPerDayDraft={5}
          setNewPerDayDraft={vi.fn()}
          savingTarget={false}
          boostingNew={false}
          onSaveStudyTarget={vi.fn()}
          onBoostExtraNew={vi.fn()}
          onDecideStaged={vi.fn()}
          onBatchStaged={vi.fn()}
          onUndoAutoEnqueued={vi.fn()}
          onChangeWorkspaceScope={vi.fn()}
          onStart={vi.fn()}
          onStartIds={vi.fn()}
          onOpenImport={vi.fn()}
          onRefresh={vi.fn()}
          onSetNotice={vi.fn()}
          starting={false}
          revision={0}
          isFocusedStudySurface={false}
          isResearchStudioSurface={false}
          hasNarrowTaxonomyScope={false}
          practiceMode="interleaved"
          onChangePracticeMode={vi.fn()}
        />
        <OverconfidentBlindSpotsCard
          subjectId="j_math"
          onInspectEntry={vi.fn()}
          onStartTargeted={vi.fn()}
          items={[
            {
              kc_id: "k1",
              kc_name: "全等符号 $ \\cong $",
              module_id: "u06",
              trap_count: 2,
              cbm_samples: 3,
              overconfident_rate: 0.67,
              last_trap_at: 1700000000,
              sample_entry_id: null,
            },
          ]}
        />
        <TaxonomyKcPicker
          entryId={1}
          canonicalKcs={[{ kc_id: "k1", label: "求导 $\\frac{dy}{dx}$", count: 1 } as never]}
          onClose={vi.fn()}
        />
        <CockpitClosedLoopBar
          loopStats={{
            due_mistakes_count: 1,
            transfer_verified_count: 2,
            top_roi_weaknesses: [
              { kc_id: "k1", kc_label: "矩阵秩 $\\mathrm{rank}(A)$", mastery_pct: 40, retrievability_pct: 70 },
            ],
            active_blindspot_tags: [],
          } as never}
          ledger={null}
          onOpenBootstrap={vi.fn()}
          onOpenCheatsheet={vi.fn()}
        />
        <WorkedExampleLadderCard
          kcId="k1"
          kcLabel="方差 $\\mathrm{Var}(X)$"
        />
        <PracticeCompletion
          cramOnly={false}
          roundAgainCount={0}
          againCount={0}
          backLabel={undefined}
          complete
          mode="minimal"
          nextDue={null}
          onClose={vi.fn()}
          phase2NewLesson={{
            path_name: "高数",
            module_name: "导数 $\\mathbb{R}$",
            kp_name: "中值定理 $f'(\\xi)$",
            href: "/learning/mastery/p1",
          } as never}
          questions={[]}
          recapFailed={false}
          retryMistakes={vi.fn()}
          roundRecaps={[]}
          saved={1}
          sessionRunId="r1"
          sessionWorkspaceId=""
          setRecapAttempt={vi.fn()}
          skipped={0}
          t={((k: string) => k) as never}
        />
      </>,
    );

    expect(await screen.findByTestId("subject-diagnosis-panel")).toBeInTheDocument();
    const tree = screen.getByTestId("review-scope-tree");
    expect(tree.textContent).toContain("高中数学");
    expect(tree.textContent).not.toContain("h_math");
    expect(tree.textContent).not.toContain("0 · 91%");
    expect(tree.textContent).not.toContain("0 · 15");
    fireEvent.click(screen.getByTestId("review-tree-explore-more-btn"));
    expect(screen.getByTestId("review-tree-subject-j_math").textContent).toBe("初中数学");

    const diag = screen.getByTestId("subject-diagnosis-panel");
    expect(diag.textContent).toContain("高中数学");
    expect(diag.textContent).not.toContain("h_math");
    expect(diag.textContent).not.toContain("KCs");
    expect(diag.textContent).not.toContain("· R ");

    // All formula wrappers rendered KaTeX with zero katex-error
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(6);
    expect(container.querySelectorAll(".katex-error").length).toBe(0);
    expect(container.textContent).not.toContain("$ \\alpha $");
    expect(container.textContent).not.toContain("$ \\cong $");
    unmount();

    // English locale check: ReviewSubjectDiagnosisPanel uses "Concepts covered", zero "KCs"
    const enI18n = initI18n("en");
    await act(async () => {
      await enI18n.changeLanguage("en");
    });
    try {
      const { container: enDiagContainer, unmount: unmountEnDiag } = render(
        <ReviewSubjectDiagnosisPanel
          subjectId="h_math"
          workspaceId="*"
          overview={null}
          onStartTargeted={vi.fn()}
          onInspectEntry={vi.fn()}
          onOpenExport={vi.fn()}
        />,
      );
      await waitFor(() => {
        expect(enDiagContainer.textContent).toContain("Concepts covered");
      });
      expect(enDiagContainer.textContent).not.toContain("KCs");
      unmountEnDiag();
    } finally {
      await act(async () => {
        await enI18n.changeLanguage("zh");
      });
    }
  });

  it("AdaptivePlacementDialog header renders KaTeX on module_name and kc_name", async () => {
    type Placement = Awaited<ReturnType<typeof stemAtlasApi.startStemPlacement>>;
    let resolvePlacement!: (placement: Placement) => void;
    const started = new Promise<Placement>((resolve) => {
      resolvePlacement = resolve;
    });
    vi.spyOn(stemAtlasApi, "startStemPlacement").mockReturnValue(started);
    const placement: Placement = {
      session_token: "tok_ap",
      path_id: "p_ap",
      subject_id: "h_math",
      completed: false,
      question_index: 1,
      min_questions: 5,
      max_questions: 10,
      current_item: {
        item_id: "ap_1",
        template_id: "tpl_ap",
        atlas_kc_id: "h_math.u01.t01.s1",
        module_name: "集合 $\\mathbb{R}$",
        kc_name: "子集关系 $A \\subseteq B$",
        question_type: "choice",
        prompt: "判断 $A \\subseteq B$",
        options: { A: "成立", B: "不成立" },
      },
    };

    render(
      <AdaptivePlacementDialog
        open
        pathId="p_ap"
        subjectId="h_math"
        onClose={vi.fn()}
        onApplied={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("stem-placement-start-btn"));
    // The dialog is already present at launch. Wait for the quiz itself.
    const dialog = screen.getByTestId("stem-adaptive-placement-dialog");
    expect(screen.queryByTestId("stem-placement-option-A")).toBeNull();
    await act(async () => resolvePlacement(placement));
    expect(await screen.findByTestId("stem-placement-option-A")).toBeEnabled();
    for (const label of ["集合", "子集关系", "判断"]) {
      expect(screen.getByText(label).querySelector(".katex")).toBeInTheDocument();
    }
    expect(dialog.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(3);
    expect(dialog.textContent).not.toContain("$A \\subseteq B$");
  });

  it("B4a: LearningShell omits retired duplicate subbar and ReviewScopeTree/TaxonomyKcPicker sanitize math in attributes & options", () => {
    const { rerender } = render(
      <LearningShell title="Review" subtitle="Sub">
        <div>Body</div>
      </LearningShell>,
    );
    expect(screen.queryByTestId("learning-workspace-subbar")).toBeNull();

    rerender(
      <LearningShell hideSubbar title="Review" subtitle="Sub">
        <div>Body</div>
      </LearningShell>,
    );
    expect(screen.queryByTestId("learning-workspace-subbar")).toBeNull();

    const mathOverview = {
      timezone: "UTC",
      total_cards: 5,
      total_due: 1,
      total_overdue: 0,
      uncategorized_count: 0,
      backfill_pending: false,
      unavailable_workspaces: [],
      stem_groups: {
        junior_high: [
          {
            subject_id: "j_phys",
            grade_band: "junior_high" as const,
            track: "stem" as const,
            name: "初中物理",
            activated: true,
            linked_path_id: "p_jp",
            content_workspace_id: "",
            total_kcs: 100,
            covered_kcs: 3,
            total_cards: 5,
            due_count: 1,
            overdue_count: 0,
            unresolved_mistakes: 0,
            leech_count: 0,
            avg_mastery_pct: 2,
            covered_avg_mastery_pct: 81,
            avg_retrievability_pct: 80,
            modules: [
              {
                module_id: "j_phys.u03",
                name: "物态变化 $0^\\circ\\text{C}$",
                order: 3,
                total_kcs: 10,
                covered_kcs: 2,
                total_cards: 3,
                due_count: 1,
                overdue_count: 0,
                avg_mastery_pct: 16,
                covered_avg_mastery_pct: 80,
                avg_retrievability_pct: 80,
              },
            ],
          },
        ],
        high_school: [],
        university: [],
      },
      custom_subjects: [],
    };

    render(
      <>
        <ReviewScopeTree
          overview={mathOverview}
          scope={{ ...EMPTY_REVIEW_SCOPE, subjectId: "j_phys" }}
          onSelectOverview={vi.fn()}
          onSelectSubject={vi.fn()}
          onSelectModule={vi.fn()}
          onSelectUncategorized={vi.fn()}
        />
        <TaxonomyKcPicker
          entryId={1}
          initialGradeBand="junior_high"
          initialSubjectId="j_phys"
          overview={mathOverview}
          onClose={vi.fn()}
        />
      </>,
    );

    const modBtn = screen.getByTestId("review-tree-module-j_phys.u03");
    expect(modBtn.querySelector(".katex")).not.toBeNull();
    expect(modBtn.querySelectorAll(".katex-error")).toHaveLength(0);

    const modSelect = screen.getByTestId("taxonomy-module-select");
    expect(modSelect.textContent).toContain("0°C");
    expect(modSelect.textContent).not.toContain("$");
    expect(modSelect.textContent).not.toContain("\\circ");
  });
});
