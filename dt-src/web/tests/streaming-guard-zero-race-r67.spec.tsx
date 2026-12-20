import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ChatMessageList } from "@/features/chat/messages/ChatMessageList";
import { initI18n } from "@/i18n/init";
import { emitLiveTurnGuard } from "@/lib/closed-loop-api";
import * as closedLoopApi from "@/lib/closed-loop-api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/chat/sess_r67_p02",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/closed-loop-api", async (original) => ({
  ...(await original<typeof closedLoopApi>()),
  fetchSessionTurnGuards: vi.fn().mockResolvedValue({}),
}));

initI18n("zh");

beforeEach(() => {
  vi.clearAllMocks();
});

it.each([false, true])("applies the live fold and reveals the full solution only on unfold (video task: %s)", async (isVideoTask) => {
  const gatedPrefix =
    "我们先用分部积分法，把幂函数选作 u 以便求导降次。你能先写出第一步展开式吗？";
  const fullDerivation =
    `${gatedPrefix}\n\n顺便算完：代入上下限 0 到 1，最终答案是 1。`;

  render(
    <ChatMessageList
      sessionId="sess_r67_p02"
      isStreaming={false}
      language="zh"
      onCopyAssistantMessage={vi.fn()}
      onRegenerateMessage={vi.fn()}
      messages={[
        {
          id: 101,
          role: "user",
          parentMessageId: null,
          content: isVideoTask
            ? "请基于当前视频的字幕提取学习要点。使用 read_material。"
            : "求解定积分 ∫_0^1 x e^x dx",
          capability: "chat",
        },
        {
          id: 102,
          role: "assistant",
          parentMessageId: 101,
          content: isVideoTask ? fullDerivation : gatedPrefix,
          capability: "chat",
          events: [],
        },
      ]}
    />,
  );

  // Push live turn_guard via emitLiveTurnGuard (simulating ChatStateAdapter DONE arrival with 0ms polling)
  act(() => {
    emitLiveTurnGuard({
      turn_id: "turn_live_102",
      session_id: "sess_r67_p02",
      assistant_message_id: 102,
      pedagogy_mode: "try_first",
      is_first_turn: true,
      student_tried_first: false,
      leaked: true,
      leak_fold_char_offset: gatedPrefix.length,
      followup_question: "先试着写出分部积分第一步式子？",
      tutor_consistency: "consistent",
      student_attempt_graded: false,
      student_attempt_correct: null,
      knowledge_point: "定积分分部积分",
      full_content: fullDerivation,
    });
  });

  expect(await screen.findByTestId("runtime-leak-fold-card", {}, { timeout: 5000 })).toBeTruthy();
  if (isVideoTask) expect(screen.queryByText(/使用 read_material/)).toBeNull();
  expect(document.body.textContent).toContain("分部积分法");
  expect(document.body.textContent).not.toContain("最终答案是 1");

  // Clicking "显示完整解" immediately reveals `full_content` without needing a page reload!
  fireEvent.click(screen.getByTestId("runtime-leak-unfold-btn"));
  expect(document.body.textContent).toContain("最终答案是 1");
});


it("offers retry on a fully folded reply without exposing any of it", async () => {
  const retry = vi.fn();
  const original = { id: 301, role: "user" as const, parentMessageId: null, content: "只给我一点提示", capability: "chat" as const };
  render(
    <ChatMessageList
      sessionId="guard-zero"
      isStreaming={false}
      language="zh"
      onCopyAssistantMessage={vi.fn()}
      onRegenerateMessage={vi.fn()}
      onRetryTurn={retry}
      messages={[original, {
        id: 302, role: "assistant", parentMessageId: 301, content: "最终答案为四十二。",
        capability: "chat", events: [],
      }]}
    />,
  );
  act(() => {
    emitLiveTurnGuard({
      turn_id: "turn_302", session_id: "guard-zero", assistant_message_id: 302,
      pedagogy_mode: "coach", is_first_turn: true, student_tried_first: false,
      leaked: true, leak_fold_char_offset: 0, full_content: "最终答案为四十二。",
      followup_question: "先看等式右边。", tutor_consistency: "consistent",
      student_attempt_graded: false, student_attempt_correct: null, knowledge_point: "等式",
    });
  });
  expect(await screen.findByTestId("runtime-leak-fold-card")).toBeTruthy();
  expect(document.body.textContent).not.toContain("四十二");
  const reply = screen.getByTestId("runtime-leak-fold-card").closest<HTMLElement>('[data-chat-message-role="assistant"]');
  expect(reply).toBeTruthy();
  expect(within(reply!).queryByRole("button", { name: /复制|Copy/i })).toBeNull();
  fireEvent.click(within(reply!).getByRole("button", { name: /重试|Retry/i }));
  expect(retry).toHaveBeenCalledWith(expect.objectContaining({ id: 301, content: original.content }));
  expect(document.body.textContent).not.toContain("四十二");
});
