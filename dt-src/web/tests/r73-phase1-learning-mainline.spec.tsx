import React from "react";
import { afterEach, describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const stableT = (key: string, opts?: Record<string, unknown>) => {
  if (opts && typeof opts === "object") {
    let out = key;
    for (const [k, v] of Object.entries(opts)) {
      out = out.replaceAll(`{{${k}}}`, String(v));
    }
    return out;
  }
  return key;
};
const stableI18n = { language: "zh" };

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: stableT, i18n: stableI18n }),
}));

const apiFetchMock = vi.fn();
vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  apiUrl: (path: string) => path,
}));

const sendMessageMock = vi.fn();
vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: { isStreaming: false },
    sendMessage: sendMessageMock,
    cancelStreamingTurn: vi.fn(),
  }),
}));

vi.mock("@/lib/reading-turn-state", () => ({
  setReadingViewport: vi.fn(),
}));

import { LearningProposalCard } from "@/components/chat/home/LearningProposalCard";
import { TurnPostActionBar } from "@/features/chat/messages/TurnPostActionBar";
import { VideoStudyComposer } from "@/components/reading/workspace/VideoStudyComposer";

describe("TARN R73 Phase 1 · Learning Mainline & Video Workbench", () => {
  afterEach(() => vi.unstubAllGlobals());

  beforeEach(() => {
    apiFetchMock.mockReset();
    sendMessageMock.mockReset();
  });

  it("renders LearningProposalCard and applies idempotently on click", async () => {
    vi.stubGlobal("fetch", apiFetchMock);
    apiFetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST" && url.includes("/proposals/prop_abc123/apply")) {
        return Response.json({
          ok: true, already_applied: false, proposal_id: "prop_abc123", route: "/learning/mastery/c1",
        });
      }
      return Response.json({
        proposal_id: "prop_abc123", kind: "mastery_course", title: "考研数学一系统掌握",
        summary: "12 周三轮进阶路线", status: "pending", result: null, created_at: 100, applied_at: null,
        payload: { proposal_id: "prop_abc123", kind: "mastery_course", title: "考研数学一系统掌握",
          summary: "12 周三轮进阶路线", chapters: [{ title: "极限与连续" }, { title: "中值定理" }] },
      });
    });

    render(
      <LearningProposalCard
        proposal={{
          proposal_id: "prop_abc123",
          kind: "mastery_course",
          title: "考研数学一系统掌握",
          summary: "12 周三轮进阶路线",
          modules: [{ name: "极限与连续" }, { name: "中值定理" }],
        }}
      />,
    );

    const applyBtn = await screen.findByTestId("learning-proposal-apply-btn");
    fireEvent.click(applyBtn);

    await waitFor(() => {
      expect(screen.getByTestId("learning-proposal-open-link")).toBeInTheDocument();
    });
    const postCalls = apiFetchMock.mock.calls.filter(
      ([u, init]) => String(u).includes("/apply") && (init as RequestInit)?.method === "POST",
    );
    expect(postCalls).toHaveLength(1);
  });

  it("TurnPostActionBar yields completely when inline card or choice is present and never duplicates check buttons", () => {
    const { container, rerender } = render(
      <TurnPostActionBar
        userPrompt="讲一下拉格朗日中值定理"
        assistantAnswer={"拉格朗日中值定理指出：若函数在闭区间连续且在开区间可导，则存在一点导数等于割线斜率。".repeat(3)}
        sessionId="sess_1"
        turnId="turn_1"
        isLastAssistant={true}
        hasInlineCards={true}
        onSendFollowup={vi.fn()}
      />,
    );
    expect(container.firstChild).toBeNull();

    rerender(
      <TurnPostActionBar
        userPrompt="讲一下拉格朗日中值定理"
        assistantAnswer={"拉格朗日中值定理指出：若函数在闭区间连续且在开区间可导，则存在一点导数等于割线斜率。".repeat(3)}
        sessionId="sess_1"
        turnId="turn_1"
        isLastAssistant={true}
        hasInlineCards={false}
        onSendFollowup={vi.fn()}
      />,
    );

    expect(screen.getByTestId("turn-post-action-bar")).toBeInTheDocument();
    expect(screen.getByTestId("guided-followup-bar")).toBeInTheDocument();
    // Guided followup bar has only "Explain more simply" + "Go deeper" — never a duplicate check button
    const followupBtns = screen.getByTestId("guided-followup-bar").querySelectorAll("button");
    expect(followupBtns).toHaveLength(2);
  });

  it("VideoStudyComposer accepts Ctrl+V pasted image and attaches freeze-frame chip", async () => {
    render(
      <VideoStudyComposer
        linked={[]}
        clear={vi.fn()}
      />,
    );

    const textarea = screen.getByRole("textbox");
    const pngBytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]);
    const file = new File([pngBytes], "board.png", { type: "image/png" });

    fireEvent.paste(textarea, {
      clipboardData: {
        items: [
          {
            type: "image/png",
            getAsFile: () => file,
          },
        ],
        files: [file],
      },
    });

    await waitFor(() => {
      expect(screen.getByTestId("video-freeze-frame-chip")).toBeInTheDocument();
    });
  });
});
