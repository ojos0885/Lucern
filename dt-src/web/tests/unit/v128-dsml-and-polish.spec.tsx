import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";

import ToastViewport from "@/components/common/ToastViewport";
import { TeachingMicrocard } from "@/components/chat/home/TeachingMicrocard";
import { ObservedVisualStateChip } from "@/components/visualize/ObservedVisualStateChip";
import {
  resolveSubtitleDisplayText,
  sanitizeSubtitleDisplayText,
} from "@/features/whiteboard/components/WhiteboardSubtitleBar";
import { fetchWhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";
import { dismissNotification, notify } from "@/lib/notifications";
import { linkifyLocatorCitations } from "@/lib/reading-citations";
import {
  publishObservedVisualState,
  resetObservedVisualStateForTest,
} from "@/lib/visual-state-store";
import * as typedClient from "@/shared/api/typed-client";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && typeof opts.title === "string") {
        return `${key}(${opts.title})`;
      }
      if (opts && typeof opts.defaultValue === "string") {
        return opts.defaultValue;
      }
      return key;
    },
    i18n: { language: "zh", t: (k: string) => k },
  }),
}));

afterEach(() => {
  cleanup();
  resetObservedVisualStateForTest();
  vi.restoreAllMocks();
});

describe("v1.2.8 whiteboard & reader polish regressions", () => {
  it("passes 120s timeoutMs when fetching AI live whiteboard deck", async () => {
    const spy = vi
      .spyOn(typedClient, "apiRequest")
      .mockResolvedValue({ deck_id: "d1" } as never);

    await fetchWhiteboardLessonDeck("path_u_calc", "u_calc.u03.t03.s1", {
      language: "zh",
      aiLive: true,
    });
    expect(spy).toHaveBeenLastCalledWith(
      "get",
      "/api/mastery-paths/topics/{path_id}/whiteboard-frames/{kp_id}",
      expect.objectContaining({
        timeoutMs: 120_000,
        query: { language: "zh", ai_live: true },
      }),
    );

    await fetchWhiteboardLessonDeck("path_u_calc", "u_calc.u03.t03.s1", {
      language: "zh",
    });
    const offlineOpts = spy.mock.calls[1]?.[2] as Record<string, unknown>;
    expect(offlineOpts.timeoutMs).toBeUndefined();
  });

  it("renders top-center notifications outside the bottom-right viewport", () => {
    render(<ToastViewport />);
    let topId = 0;
    let bottomId = 0;
    act(() => {
      topId = notify("已生成 AI 深度精讲板书", {
        tone: "success",
        placement: "top-center",
        durationMs: 0,
      });
      bottomId = notify("常规提示", {
        tone: "info",
        durationMs: 0,
      });
    });

    const topViewport = document.querySelector('[data-toast-viewport="top-center"]');
    const bottomViewport = document.querySelector('[data-toast-viewport="true"]');
    expect(topViewport).not.toBeNull();
    expect(bottomViewport).not.toBeNull();
    expect(topViewport?.textContent).toContain("已生成 AI 深度精讲板书");
    expect(bottomViewport?.textContent).toContain("常规提示");
    expect(bottomViewport?.textContent).not.toContain("已生成 AI 深度精讲板书");

    act(() => {
      dismissNotification(topId);
      dismissNotification(bottomId);
    });
  });

  it("truncates long titles inside ObservedVisualStateChip so the clear button stays unclipped", () => {
    publishObservedVisualState({
      visualId: "vis-clt",
      sessionKey: "s-1",
      title: "指数分布样本：标准化总和的直方图 vs 标准正态密度曲线对比演示",
      state: { n: 100, skew: 0.2 },
    });

    render(<ObservedVisualStateChip sessionKey="s-1" />);
    const chip = screen.getByTestId("observed-visual-state-chip");
    const clearBtn = screen.getByTestId("observed-visual-state-clear");
    expect(chip.querySelector(".overflow-hidden")).not.toBeNull();
    const titleSpan = chip.querySelector("span[title]");
    expect(titleSpan?.className).toContain("truncate");
    expect(titleSpan?.className).not.toContain("shrink-0");
    expect(clearBtn).toBeVisible();
  });

  it("normalizes Chinese-adjacent ASCII xi in whiteboard subtitles without touching English words", () => {
    expect(sanitizeSubtitleDisplayText("存在中值点，在 xi 点处切线平行于割线。")).toBe(
      "存在中值点，在 $\\xi$ 点处切线平行于割线。",
    );
    expect(
      sanitizeSubtitleDisplayText("The axis and matrix exist in this pixel grid."),
    ).toBe("The axis and matrix exist in this pixel grid.");
    expect(
      resolveSubtitleDisplayText(
        {
          subtitle_zh: "在 xi 点满足导数等于平均变化率。",
          spoken_narration_zh: "",
          tts_text_zh: "",
        } as never,
        "在 xi 点满足导数等于平均变化率。",
      ),
    ).toBe("在 $\\xi$ 点满足导数等于平均变化率。");
  });

  it("linkifies multi-page [p.64,66] citations inside TeachingMicrocard misconception cards", () => {
    const linkify = (raw: string) =>
      linkifyLocatorCitations(raw, {
        materialId: "59a423d4698d307d",
        materialRevision: 1,
        maxLocator: 120,
      });

    render(
      <TeachingMicrocard
        card={{
          type: "misconception",
          title: "一般方阵 vs 实对称矩阵",
          trap: "误以为所有方阵都能正交相似对角化 [p.61]。",
          truth: "只有实对称矩阵一定可以正交相似对角化，详见对比 [p.64,66]。",
          example: "参考例题 [p.66] 验证正交单位化步骤。",
        }}
        linkifyText={linkify}
      />,
    );

    const links = Array.from(document.querySelectorAll('a[href^="#dt-material-"]'));
    const hrefs = links.map((a) => a.getAttribute("href"));
    expect(hrefs).toContain("#dt-material-59a423d4698d307d-revision-1-locator-61");
    expect(hrefs).toContain("#dt-material-59a423d4698d307d-revision-1-locator-64");
    expect(hrefs).toContain("#dt-material-59a423d4698d307d-revision-1-locator-66");
  });
});
