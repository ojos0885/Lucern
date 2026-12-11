import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ChapterBossCheckpointModal } from "@/components/space/learning/ChapterBossCheckpointModal";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

const startMock = vi.fn();
const submitMock = vi.fn();

vi.mock("@/lib/closed-loop-api", () => ({
  startChapterCheckpoint: (...args: unknown[]) => startMock(...args),
  submitChapterCheckpoint: (...args: unknown[]) => submitMock(...args),
}));

describe("Round 68 P0.2: Honest Unverifiable Offline Non-STEM Boss Checkpoint", () => {
  it.each([
    ["boss", false, false],
    ["pretest", false, false],
    ["pretest", true, true],
  ] as const)("does not award mastery or a baseline for %s (verifiable=%s, timed_out=%s)", async (mode, verifiable, timedOut) => {
    startMock.mockResolvedValue({
      checkpoint_id: "chk_law_1",
      path_id: "law_boss_r68",
      module_id: "mod_law_core",
      module_name: "正当防卫与善意取得",
      mode,
      time_limit_sec: 300,
      hints_enabled: false,
      pass_threshold_pct: 80,
      verifiable,
      unverifiable_reason: "offline_non_stem",
      unseen_transfer_count: 0,
      questions: [
        {
          item_id: "boss_q1",
          kc_id: "kp_self_def",
          kc_name: "正当防卫的成立要件",
          question: "【离线自测练习 · 暂不可验证】请阐述正当防卫的适用前提与反例。",
          question_type: "short_answer",
          options: {},
          is_unseen_transfer: false,
        },
      ],
    });
    submitMock.mockResolvedValue({
      checkpoint_id: "chk_law_1",
      path_id: "law_boss_r68",
      module_id: "mod_law_core",
      module_name: "正当防卫与善意取得",
      mode,
      verifiable,
      unverifiable_reason: "offline_non_stem",
      passed: false,
      verified_chapter_mastery: false,
      next_module_locked: false,
      timed_out: timedOut,
      elapsed_sec: 45,
      score_earned: verifiable ? 1 : 0,
      score_total: verifiable ? 1 : 0,
      score_pct: verifiable ? 100 : 0,
      queued_phase1_count: 0,
      queued_entry_ids: [],
      results: [
        {
          item_id: "boss_q1",
          kc_id: "kp_self_def",
          kc_name: "正当防卫的成立要件",
          is_unseen_transfer: false,
          user_answer: "针对正在进行的不法侵害",
          expected_answer: "",
          correct: verifiable ? true : null,
          grading_tier: verifiable ? "exact" : "undetermined",
          explanation: "离线自测不颁发金章",
        },
      ],
      feedback_summary: "本次非理科章节处于离线练习状态（暂不可验证），未颁发「闭卷真掌握」金章。",
    });

    const onPassed = vi.fn();
    render(
      <ChapterBossCheckpointModal
        pathId="law_boss_r68"
        moduleId="mod_law_core"
        moduleName="正当防卫与善意取得"
        mode={mode}
        onPassed={onPassed}
        onClose={vi.fn()}
      />,
    );

    fireEvent.change(await screen.findByTestId("boss-input-1"), {
      target: { value: "必须针对正在进行的不法侵害且未明显超过必要限度。" },
    });
    expect(screen.getByRole("dialog")).toHaveAttribute("aria-modal", "true");
    fireEvent.click(screen.getByTestId("chapter-boss-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("chapter-boss-result-panel")).toBeTruthy();
    });
    if (!verifiable) {
      expect(screen.getByTestId("chapter-boss-unverifiable-banner")).toBeTruthy();
      expect(screen.getByText("Not Graded")).toBeTruthy();
    }
    expect(screen.queryByTestId("chapter-pretest-result-pill")).toBeNull();
    expect(screen.queryByTestId("chapter-boss-unlocked-pill")).toBeNull();
    expect(onPassed).not.toHaveBeenCalled();
  });
});
