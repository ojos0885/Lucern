import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TurnMicroCheckBar } from "@/features/chat/messages/TurnMicroCheckBar";
import { ModuleOutline } from "@/components/space/learning/ModuleOutline";
import type { MasteryTopic } from "@/lib/learning-api";

const apiMocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <span>{content}</span>,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: { language: "zh" },
  }),
}));

describe("Round 67 P1.2: Chat Single-Action State Machine (Q9) & Chapter Boss Checkpoint (Q10)", () => {
  beforeEach(() => { vi.stubGlobal("fetch", apiMocks.apiFetch); });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  it("hides study action bar completely on casual or short factual Q&A", () => {
    const { container } = render(
      <TurnMicroCheckBar
        userPrompt="你好！"
        assistantAnswer="你好！今天想复习哪一门课程？"
      />,
    );
    expect(container.querySelector('[data-testid="turn-closed-loop-bar"]')).toBeNull();
  });

  it("renders strictly 1 Primary CTA + overflow menu button (2 buttons total) on problem vs concept replies", () => {
    // 1. Problem / math explanation -> Primary CTA is worked-example-ladder-trigger + more button
    const { unmount } = render(
      <TurnMicroCheckBar
        userPrompt="求解定积分 $\int_0^1 2x e^{x^2} dx$"
        assistantAnswer={"令 $u = x^2$，则 $du = 2x dx$，积分区间保持 $[0,1]$，最终结果为 $e - 1$。".repeat(3)}
        isLastAssistant
        onPrefillComposer={vi.fn()}
      />,
    );
    const bar1 = screen.getByTestId("turn-closed-loop-bar");
    expect(bar1.querySelectorAll("button").length).toBe(2);
    expect(screen.getByTestId("worked-example-ladder-trigger")).toBeTruthy();
    expect(screen.getByTestId("turn-pedagogy-more-btn")).toBeTruthy();
    expect(screen.queryByTestId("capture-turn-mistake-btn")).toBeNull();

    // Opening overflow menu reveals secondary actions
    fireEvent.click(screen.getByTestId("turn-pedagogy-more-btn"));
    expect(screen.getByTestId("turn-pedagogy-more-menu")).toBeTruthy();
    expect(screen.getByTestId("turn-micro-check-trigger")).toBeTruthy();
    expect(screen.getByTestId("capture-turn-mistake-btn")).toBeTruthy();
    unmount();

    // 2. Conceptual explanation -> Primary CTA is turn-micro-check-trigger + more button
    render(
      <TurnMicroCheckBar
        userPrompt="为什么正当防卫必须针对正在进行的不法侵害？"
        assistantAnswer={
          "因为正当防卫的立法目的在于制止正在发生的法益侵害；若侵害尚未开始或已经结束，实施反击则属于防卫不适时，不再具备正当防卫的阻却违法性基础。"
        }
      />,
    );
    const bar2 = screen.getByTestId("turn-closed-loop-bar");
    expect(bar2.querySelectorAll("button").length).toBe(2);
    expect(screen.getByTestId("turn-micro-check-trigger")).toBeTruthy();
    expect(screen.getByTestId("turn-pedagogy-more-btn")).toBeTruthy();
  });

  it("launches 5-Min Chapter Boss Checkpoint from ModuleOutline and unlocks gold badge on >=80%", async () => {
    let submitAttempts = 0;
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/chapter-checkpoint/start")) {
        return new Response(
          JSON.stringify({
            checkpoint_id: "chk_ui_1",
            path_id: "p_1",
            module_id: "m1",
            module_name: "行列式与特征值",
            time_limit_sec: 300,
            hints_enabled: false,
            pass_threshold_pct: 80,
            unseen_transfer_count: 1,
            questions: [
              {
                item_id: "boss_q1",
                kc_id: "kp_1",
                kc_name: "矩阵特征值",
                question: "求对角矩阵 diag(3, 7) 的特征值之和",
                question_type: "fill_blank",
                options: {},
                is_unseen_transfer: true,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/chapter-checkpoint/chk_ui_1/submit")) {
        if (++submitAttempts === 1) {
          return new Response(JSON.stringify({ detail: "Temporarily unavailable" }), { status: 503 });
        }
        return new Response(
          JSON.stringify({
            checkpoint_id: "chk_ui_1",
            path_id: "p_1",
            module_id: "m1",
            module_name: "行列式与特征值",
            passed: true,
            verified_chapter_mastery: true,
            next_module_locked: false,
            timed_out: false,
            elapsed_sec: 42,
            score_earned: 5,
            score_total: 5,
            score_pct: 100,
            queued_phase1_count: 0,
            queued_entry_ids: [],
            results: [
              {
                item_id: "boss_q1",
                kc_id: "kp_1",
                kc_name: "矩阵特征值",
                is_unseen_transfer: true,
                user_answer: "10",
                expected_answer: "10",
                correct: true,
                grading_tier: "numeric",
                explanation: "",
              },
            ],
            feedback_summary: "闭卷通关！",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    const topic: MasteryTopic = {
      path_id: "p_1",
      name: "线性代数",
      metadata: {
        path_id: "p_1",
        goal: "掌握特征值",
        description: "",
        emoji: "📘",
        map_seed: 1,
        status: "active",
        created_at: 1,
        updated_at: 2,
      },
      sources: [],
      path_revision: 1,
      next: {
        action: "explain",
        knowledge_point_id: "kp_1",
        knowledge_point_name: "矩阵特征值",
        knowledge_point_type: "procedure",
        status: "learning",
        gate: "quantitative",
        mastery: 0.5,
        threshold: 0.85,
        reason: "",
        forgetting_risk: 0,
        pending_prompt: "",
        session_id: "",
      },
      map: {
        name: "线性代数",
        counts: { mastered: 1, learning: 0, new: 0, total: 1 },
        due_reviews: 0,
        complete: true,
        modules: [
          {
            id: "m1",
            name: "行列式与特征值",
            objective: "独立计算特征值与迹",
            order: 0,
            mastered: 1,
            total: 1,
            knowledge_points: [
              {
                id: "kp_1",
                name: "矩阵特征值",
                type: "procedure",
                prerequisite_ids: [],
                topic_source_ids: [],
                status: "mastered",
                mastery: 1,
                mastery_source: "system",
                override_note: "",
              },
            ],
          },
        ],
      },
      reviews: [],
      learner_profile: null,
      session_count: 1,
      updated_at: 2,
    };

    render(
      <ModuleOutline
        topic={topic}
        revision={1}
        selectedId={null}
        zh={true}
        onSelect={() => {}}
        onOverride={async () => {}}
      />,
    );

    expect(screen.queryByTestId("chapter-boss-gold-badge")).toBeNull();
    fireEvent.click(screen.getByTestId("chapter-boss-trigger-btn"));

    const modal = await screen.findByTestId("chapter-boss-checkpoint-modal");
    expect(modal).toBeTruthy();
    expect(await screen.findByTestId("boss-unseen-transfer-badge")).toBeTruthy();

    fireEvent.change(screen.getByTestId("boss-input-1"), { target: { value: "10" } });
    fireEvent.click(screen.getByTestId("chapter-boss-submit-btn"));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect((screen.getByTestId("boss-input-1") as HTMLInputElement).value).toBe("10");
    fireEvent.click(screen.getByTestId("chapter-boss-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("chapter-boss-gold-badge")).toBeTruthy();
    });
  });
});
