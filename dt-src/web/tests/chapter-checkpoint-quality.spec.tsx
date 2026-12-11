import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ensureLanguage, initI18n } from "@/i18n/init";
import { ChapterBossCheckpointModal } from "@/components/space/learning/ChapterBossCheckpointModal";
import { FastTrackPlacementModal } from "@/components/space/learning/FastTrackPlacementModal";

const startChapterMock = vi.fn();
const submitChapterMock = vi.fn();
const generatePlacementMock = vi.fn();
const submitPlacementMock = vi.fn();

vi.mock("@/lib/closed-loop-api", () => ({
  startChapterCheckpoint: (...args: unknown[]) => startChapterMock(...args),
  submitChapterCheckpoint: (...args: unknown[]) => submitChapterMock(...args),
  generateMasteryPlacement: (...args: unknown[]) => generatePlacementMock(...args),
  submitMasteryPlacement: (...args: unknown[]) => submitPlacementMock(...args),
}));

describe("Track Fix 10: Chapter Checkpoint & Placement KaTeX Quality and Regenerate UX", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    startChapterMock.mockReset();
    submitChapterMock.mockReset();
    generatePlacementMock.mockReset();
    submitPlacementMock.mockReset();
    const i18n = initI18n("en");
    await ensureLanguage("zh");
    await act(async () => {
      await i18n.changeLanguage("zh");
    });
  });

  afterEach(async () => {
    cleanup();
    const i18n = initI18n("en");
    await ensureLanguage("en");
    await act(async () => {
      await i18n.changeLanguage("en");
    });
  });

  it("renders real KaTeX for ChapterBossCheckpointModal stems, options, KC names, and graded explanations without raw $...$ leakage", async () => {
    startChapterMock.mockResolvedValue({
      checkpoint_id: "chk_stem_1",
      path_id: "stem_h_math_1",
      module_id: "h_math.m7",
      module_name: "立体几何与空间向量",
      mode: "pretest",
      time_limit_sec: 180,
      hints_enabled: false,
      pass_threshold_pct: 80,
      verifiable: true,
      unverifiable_reason: "",
      unseen_transfer_count: 1,
      questions: [
        {
          item_id: "q_geo_1",
          kc_id: "h_math.m7.k1",
          kc_name: "球体积公式 $V = \\frac{4}{3}\\pi R^3$",
          question: "已知球体半径 $R = 3$，则该球体的体积 $V = \\frac{4}{3}\\pi R^3$ 为多少？",
          question_type: "single_choice",
          options: {
            A: "$36\\pi$",
            B: "$12\\pi$",
            C: "$27\\pi$",
            D: "$108\\pi$",
          },
          is_unseen_transfer: true,
        },
      ],
    });
    submitChapterMock.mockResolvedValue({
      checkpoint_id: "chk_stem_1",
      path_id: "stem_h_math_1",
      module_id: "h_math.m7",
      module_name: "立体几何与空间向量",
      mode: "pretest",
      verifiable: true,
      unverifiable_reason: "",
      passed: true,
      verified_chapter_mastery: false,
      next_module_locked: false,
      timed_out: false,
      elapsed_sec: 22,
      score_earned: 1,
      score_total: 1,
      score_pct: 100,
      queued_phase1_count: 0,
      queued_entry_ids: [],
      results: [
        {
          item_id: "q_geo_1",
          kc_id: "h_math.m7.k1",
          kc_name: "球体积公式 $V = \\frac{4}{3}\\pi R^3$",
          is_unseen_transfer: true,
          user_answer: "$36\\pi$",
          expected_answer: "$36\\pi$",
          correct: true,
          grading_tier: "exact",
          explanation: "代入 $R = 3$，得 $V = \\frac{4}{3}\\pi \\cdot 3^3 = 36\\pi$。",
        },
      ],
      feedback_summary: "已掌握 $V = \\frac{4}{3}\\pi R^3$ 核心公式。",
    });

    render(
      <ChapterBossCheckpointModal
        pathId="stem_h_math_1"
        moduleId="h_math.m7"
        moduleName="立体几何与空间向量"
        mode="pretest"
        onClose={vi.fn()}
      />,
    );

    const qCard = await screen.findByTestId("boss-question-1");
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog.textContent).not.toContain("4/5 题");
    expect(dialog.textContent).not.toContain("金章");
    expect(screen.getByTestId("chapter-boss-submit-btn").textContent).toMatch(
      /Submit Baseline Check|提交学前基线测/,
    );
    await waitFor(() => {
      // Wait for RichMarkdownRenderer (via next/dynamic) + InlineMathText to render KaTeX
      expect(qCard.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(6);
    });
    expect(qCard.querySelectorAll(".katex-error").length).toBe(0);
    expect(qCard.textContent).not.toContain("$36\\pi$");
    expect(qCard.textContent).not.toContain("$R = 3$");
    expect(qCard.textContent).not.toContain("$V =");

    // Active quiz exposes regenerate button
    const regenBtn = screen.getByTestId("chapter-boss-regenerate-btn");
    expect(regenBtn.textContent).toContain("重新生成题目");

    // Select option A and submit
    const optionA = Array.from(qCard.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("A."),
    );
    expect(optionA).toBeTruthy();
    fireEvent.click(optionA!);
    fireEvent.click(screen.getByTestId("chapter-boss-submit-btn"));

    const resultPanel = await screen.findByTestId("chapter-boss-result-panel");
    // Explanation and expected/user answers render with KaTeX even when correct === true
    expect(resultPanel.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(5);
    expect(resultPanel.querySelectorAll(".katex-error").length).toBe(0);
    expect(resultPanel.textContent).not.toContain("$36\\pi$");
    expect(resultPanel.textContent).not.toContain("$R = 3$");
  });

  it("never displays 离线非理科章节 and supports 1-click regenerate from fallback banner, error card, and active quiz", async () => {
    startChapterMock
      .mockRejectedValueOnce(new Error("LLM timeout"))
      .mockResolvedValueOnce({
        checkpoint_id: "chk_fallback_1",
        path_id: "hum_path",
        module_id: "mod_1",
        module_name: "核心理论",
        mode: "boss",
        time_limit_sec: 300,
        hints_enabled: false,
        pass_threshold_pct: 80,
        verifiable: false,
        unverifiable_reason: "offline_non_stem",
        unseen_transfer_count: 0,
        questions: [
          {
            item_id: "fb_1",
            kc_id: "kc_1",
            kc_name: "基础概念",
            question: "请简述核心原理的边界条件。",
            question_type: "short_answer",
            options: {},
            is_unseen_transfer: false,
          },
        ],
      })
      .mockResolvedValueOnce({
        checkpoint_id: "chk_recovered_2",
        path_id: "hum_path",
        module_id: "mod_1",
        module_name: "核心理论",
        mode: "boss",
        time_limit_sec: 300,
        hints_enabled: false,
        pass_threshold_pct: 80,
        verifiable: true,
        unverifiable_reason: "",
        unseen_transfer_count: 1,
        questions: [
          {
            item_id: "rec_1",
            kc_id: "kc_1",
            kc_name: "基础概念",
            question: "下列哪项最符合核心原理的适用条件？",
            question_type: "single_choice",
            options: { A: "选项 A", B: "选项 B", C: "选项 C", D: "选项 D" },
            is_unseen_transfer: true,
          },
        ],
      });

    render(
      <ChapterBossCheckpointModal
        pathId="hum_path"
        moduleId="mod_1"
        moduleName="核心理论"
        mode="boss"
        onClose={vi.fn()}
      />,
    );

    // 1. Error card shows clear reason and regenerate button
    const errCard = await screen.findByTestId("chapter-boss-error-card");
    expect(errCard.textContent).toContain("题目生成失败：LLM timeout");
    fireEvent.click(screen.getByTestId("chapter-boss-regenerate-btn"));

    // 2. Fallback banner never shows 离线非理科章节 and includes regenerate button
    const banner = await screen.findByTestId("chapter-boss-unverifiable-banner");
    expect(banner.textContent).toContain("自查练习模式");
    expect(document.body.textContent).not.toContain("离线非理科章节");

    fireEvent.click(screen.getByTestId("chapter-boss-regenerate-btn"));

    // 3. Recovered online quiz renders and still offers regenerate button
    await waitFor(() => {
      expect(screen.getByTestId("boss-question-1").textContent).toContain(
        "下列哪项最符合核心原理的适用条件？",
      );
    });
    expect(startChapterMock).toHaveBeenCalledTimes(3);
    expect(screen.getByTestId("chapter-boss-regenerate-btn")).toBeTruthy();
  });

  it("renders FastTrackPlacementModal with clear error/regenerate UX and full KaTeX across stems, options, and explanations", async () => {
    generatePlacementMock
      .mockRejectedValueOnce(new Error("Model service offline"))
      .mockResolvedValueOnce({
        token: "pl_stem_1",
        path_id: "stem_h_math_1",
        topic_name: "高中数学",
        all_mastered: false,
        questions: [
          {
            item_id: "pl_q1",
            kp_id: "h_math.m7.k5",
            kp_name: "法向量 $\\vec{n}$ 计算",
            module_name: "立体几何 $\\mathbb{R}^3$",
            question: "若平面 $\\alpha$ 的法向量为 $\\vec{n} = (1, 2, -2)$，则 $|\\vec{n}|$ 等于？",
            options: {
              A: "$3$",
              B: "$\\sqrt{5}$",
              C: "$5$",
              D: "$9$",
            },
          },
        ],
      })
      .mockResolvedValueOnce({
        token: "pl_stem_2",
        path_id: "stem_h_math_1",
        topic_name: "高中数学",
        all_mastered: false,
        questions: [
          {
            item_id: "pl_q2",
            kp_id: "h_math.m7.k6",
            kp_name: "线面角 $\\sin\\theta$",
            module_name: "立体几何 $\\mathbb{R}^3$",
            question: "设方向向量 $\\vec{s}=(0,0,1)$ 与法向量 $\\vec{n}=(0,1,1)$，求线面角正弦值 $\\sin\\theta$。",
            options: {
              A: "$\\frac{\\sqrt{2}}{2}$",
              B: "$\\frac{1}{2}$",
              C: "$\\frac{\\sqrt{3}}{2}$",
              D: "$1$",
            },
          },
        ],
      });

    submitPlacementMock.mockResolvedValue({
      path_id: "stem_h_math_1",
      total_tested: 1,
      exempted_count: 1,
      exempted_objective_ids: ["h_math.m7.k6"],
      remaining_weak_objectives: ["法向量 $\\vec{n}$ 正交验证"],
      results: [
        {
          item_id: "pl_q2",
          kp_id: "h_math.m7.k6",
          kp_name: "线面角 $\\sin\\theta$",
          module_name: "立体几何 $\\mathbb{R}^3$",
          passed: true,
          user_answer: "$\\frac{\\sqrt{2}}{2}$",
          correct_answer: "$\\frac{\\sqrt{2}}{2}$",
          explanation: "由 $\\sin\\theta = \\frac{|\\vec{s}\\cdot\\vec{n}|}{|\\vec{s}||\\vec{n}|} = \\frac{1}{\\sqrt{2}} = \\frac{\\sqrt{2}}{2}$。",
        },
      ],
      map: { counts: { mastered: 1, total: 2 }, modules: [] },
    });

    const onApplied = vi.fn();
    render(
      <FastTrackPlacementModal
        pathId="stem_h_math_1"
        open
        onClose={vi.fn()}
        onApplied={onApplied}
      />,
    );

    // 1. Error card shows clear Chinese/i18n message (NOT double "Retry") + regenerate button
    const errCard = await screen.findByTestId("placement-error-card");
    expect(errCard.textContent).toContain("摸底题目生成失败，请检查模型配置后重试。");
    expect(errCard.textContent).toContain("Model service offline");
    expect(errCard.textContent).not.toMatch(/Retry.*Retry/);

    fireEvent.click(screen.getByTestId("placement-regenerate-btn"));

    // 2. Loaded placement question renders KaTeX on stem, options, module, and KP
    const optA1 = await screen.findByTestId("placement-pl_q1-A");
    const modal = screen.getByTestId("mastery-fast-track-modal");
    await waitFor(() => {
      expect(modal.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(7);
    });
    expect(modal.querySelectorAll(".katex-error").length).toBe(0);
    expect(optA1.textContent).not.toContain("$3$");

    // 3. Regenerate during active quiz fetches fresh question set
    fireEvent.click(screen.getByTestId("placement-regenerate-btn"));
    const optA2 = await screen.findByTestId("placement-pl_q2-A");
    await waitFor(() => {
      expect(modal.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(7);
    });
    expect(generatePlacementMock).toHaveBeenCalledTimes(3);
    expect(modal.textContent).not.toContain("$\\frac{\\sqrt{2}}{2}$");

    // 4. Submit and verify graded results render KaTeX for KP, answers, weak objectives, and explanation
    fireEvent.click(optA2);
    fireEvent.click(screen.getByTestId("mastery-placement-submit-btn"));

    const results = await screen.findByTestId("mastery-placement-results");
    expect(onApplied).toHaveBeenCalledTimes(1);
    expect(results.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(6);
    expect(results.querySelectorAll(".katex-error").length).toBe(0);
    expect(results.textContent).not.toContain("$\\sin\\theta$");
    expect(results.textContent).not.toContain("$\\frac{\\sqrt{2}}{2}$");
  });

  it("ignores stale FastTrackPlacementModal handleSubmit resolution after close and reopen", async () => {
    generatePlacementMock
      .mockResolvedValueOnce({
        token: "tok_old",
        path_id: "stem_h_math_1",
        topic_name: "高中数学",
        all_mastered: false,
        questions: [
          {
            item_id: "q_old",
            kp_id: "h_math.m7.k5",
            kp_name: "法向量 $\\vec{n}$ 计算",
            module_name: "立体几何",
            question: "旧题：$|\\vec{n}|$ 等于？",
            options: { A: "$3$", B: "$4$", C: "$5$", D: "$6$" },
          },
        ],
      })
      .mockResolvedValueOnce({
        token: "tok_new",
        path_id: "stem_h_math_1",
        topic_name: "高中数学",
        all_mastered: false,
        questions: [
          {
            item_id: "q_new",
            kp_id: "h_math.m7.k6",
            kp_name: "线面角 $\\sin\\theta$",
            module_name: "立体几何",
            question: "新题：$\\sin\\theta$ 等于？",
            options: { A: "$1$", B: "$0$", C: "$\\frac{1}{2}$", D: "$\\frac{\\sqrt{2}}{2}$" },
          },
        ],
      });

    let resolveStaleSubmit!: (value: unknown) => void;
    const staleSubmitPromise = new Promise((resolve) => {
      resolveStaleSubmit = resolve;
    });
    submitPlacementMock.mockReturnValueOnce(staleSubmitPromise);

    const onApplied = vi.fn();
    const onClose = vi.fn();
    const { rerender } = render(
      <FastTrackPlacementModal
        pathId="stem_h_math_1"
        open={true}
        onClose={onClose}
        onApplied={onApplied}
      />,
    );

    const oldOptA = await screen.findByTestId("placement-q_old-A");
    fireEvent.click(oldOptA);
    fireEvent.click(screen.getByTestId("mastery-placement-submit-btn"));

    expect(submitPlacementMock).toHaveBeenCalledTimes(1);
    expect(submitPlacementMock).toHaveBeenCalledWith(
      expect.objectContaining({ token: "tok_old" }),
    );

    // Close modal and reopen while tok_old submission is still in flight
    rerender(
      <FastTrackPlacementModal
        pathId="stem_h_math_1"
        open={false}
        onClose={onClose}
        onApplied={onApplied}
      />,
    );
    rerender(
      <FastTrackPlacementModal
        pathId="stem_h_math_1"
        open={true}
        onClose={onClose}
        onApplied={onApplied}
      />,
    );

    const newOptA = await screen.findByTestId("placement-q_new-A");
    fireEvent.click(newOptA);
    const submitBtn = screen.getByTestId("mastery-placement-submit-btn") as HTMLButtonElement;
    expect(submitBtn.disabled).toBe(false);

    // Resolve stale tok_old submission after tok_new is active
    await act(async () => {
      resolveStaleSubmit({
        path_id: "stem_h_math_1",
        total_tested: 1,
        exempted_count: 1,
        exempted_objective_ids: ["h_math.m7.k5"],
        remaining_weak_objectives: [],
        results: [
          {
            item_id: "q_old",
            kp_id: "h_math.m7.k5",
            kp_name: "法向量 $\\vec{n}$ 计算",
            module_name: "立体几何",
            passed: true,
            user_answer: "$3$",
            correct_answer: "$3$",
            explanation: "stale result",
          },
        ],
        map: { counts: { mastered: 1, total: 2 }, modules: [] },
      });
      await staleSubmitPromise;
    });

    expect(screen.queryByTestId("mastery-placement-results")).toBeNull();
    expect(onApplied).not.toHaveBeenCalled();
    expect(screen.getByTestId("placement-q_new-A")).toBeTruthy();
    expect((screen.getByTestId("mastery-placement-submit-btn") as HTMLButtonElement).disabled).toBe(
      false,
    );
  });
});
