import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { notifySnapshotSaved } from "@/features/lab/components/notify-snapshot-saved";
import ToastViewport from "@/components/common/ToastViewport";
import { TeachingMicrocard } from "@/components/chat/home/TeachingMicrocard";
import { ObservedVisualStateChip } from "@/components/visualize/ObservedVisualStateChip";
import { Calc300Arena } from "@/features/calc-drill/components/Calc300Arena";
import { CalcWeaknessRadar } from "@/features/calc-drill/components/CalcWeaknessRadar";
import * as calcDrillApi from "@/features/calc-drill/transport/calc-drill-api";
import { OfflineSympyVerifierCard } from "@/features/lab/components/OfflineSympyVerifierCard";
import * as labClient from "@/features/lab/transport/lab-client";
import {
  resolveSubtitleDisplayText,
  sanitizeSubtitleDisplayText,
} from "@/features/whiteboard/components/WhiteboardSubtitleBar";
import { enhanceWhiteboardKitHtml } from "@/features/whiteboard/lib/kitLabHtml";
import { fetchWhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";
import { dismissNotification, notify } from "@/lib/notifications";
import { linkifyLocatorCitations } from "@/lib/reading-citations";
import {
  publishObservedVisualState,
  resetObservedVisualStateForTest,
} from "@/lib/visual-state-store";
import * as typedClient from "@/shared/api/typed-client";

const stableMockT = (key: string, opts?: Record<string, unknown>) => {
  if (opts && typeof opts.title === "string") {
    return `${key}(${opts.title})`;
  }
  if (opts && typeof opts.defaultValue === "string") {
    return opts.defaultValue;
  }
  return key;
};
const stableMockI18n = { language: "zh", t: (k: string) => k };

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: stableMockT,
    i18n: stableMockI18n,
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

  it("renders Unicode calculus alongside explicit TeX in a misconception without rewriting code or citations", () => {
    render(
      <TeachingMicrocard
        card={{
          type: "misconception",
          title: "比较 x² 与面积",
          trap: "误以为 ∫₀ˣ 是一个常数。",
          truth: "例如 x²/2 的导数是 $x$，见 [p.61]。",
          example: "单位 cm²，代码 `x²`，地址 https://example.test/x²。",
        }}
        linkifyText={(text) => text.replace("[p.61]", "[p.61](#dt-locator-61)")}
      />,
    );
    const card = screen.getByTestId("microcard-misconception");
    const formulas = Array.from(card.querySelectorAll(".katex annotation"), (node) => node.textContent);
    expect(formulas).toEqual(["x^{2}", "\\int_{0}^{x}", "\\frac{x^{2}}{2}", "x"]);
    expect(card.querySelector(".katex-error")).toBeNull();
    expect(card.querySelector('a[href="#dt-locator-61"]')).toHaveTextContent("p.61");
    expect(card).toHaveTextContent("cm²");
    expect(card).toHaveTextContent("https://example.test/x²");
  });

  it("keeps the lab snapshot confirmation and copy action away from the preset tabs", () => {
    render(<ToastViewport />);
    act(() => {
      notifySnapshotSaved(((key: string) => key) as Parameters<typeof notifySnapshotSaved>[0], "snap-demo");
    });
    expect(document.querySelector('[data-toast-viewport="top-center"]')).toBeNull();
    const stack = document.querySelector('[data-toast-viewport="true"]');
    expect(stack).toHaveTextContent("lab.snapshot.savedToast");
    expect(stack).toHaveTextContent("lab.snapshot.copyId");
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

  it("localizes Lab equation reason enums, renders per-step icons, and highlights error status card", async () => {
    vi.spyOn(labClient, "verifyLabEquation").mockResolvedValueOnce({
      equivalent: true,
      reason: "exact_symbolic",
    } as never);
    vi.spyOn(labClient, "verifyLabSteps").mockResolvedValueOnce({
      steps: [
        { index: 1, text: "2x + 4 = 10", status: "valid", hint: "" },
        { index: 2, text: "2x = 14", status: "error", hint: "" },
        { index: 3, text: "x = 7", status: "unverified", hint: "" },
      ],
      all_valid: false,
      earliest_error_step: 2,
      error_category: "algebra_slip",
      verification_tier: "deterministic_sympy",
      socratic_followup: "Check the subtraction.",
    } as never);

    render(<OfflineSympyVerifierCard />);
    fireEvent.click(screen.getByTestId("lab-sympy-verify-eq-btn"));
    const eqReason = await screen.findByTestId("lab-sympy-eq-reason");
    expect(eqReason.textContent).toContain("lab.sympy.reason.exact_symbolic");
    expect(eqReason.textContent).not.toBe("exact_symbolic");

    fireEvent.click(screen.getByRole("button", { name: "lab.sympy.tabSteps" }));
    fireEvent.click(screen.getByTestId("lab-sympy-verify-steps-btn"));
    const statusBox = await screen.findByRole("status");
    expect(statusBox).toHaveAttribute("data-verdict", "error");
    expect(statusBox.className).toContain("bg-destructive/10");
    expect(screen.getByTestId("lab-step-status-icon-1")).toHaveAttribute("data-status-icon", "valid");
    expect(screen.getByTestId("lab-step-status-icon-2")).toHaveAttribute("data-status-icon", "error");
    expect(screen.getByTestId("lab-step-status-icon-3")).toHaveAttribute("data-status-icon", "unverified");
  });

  it("fires onAttemptGraded, renders standard-answer label, and auto-refreshes CalcWeaknessRadar", async () => {
    vi.spyOn(calcDrillApi, "fetchCalcCurriculum").mockResolvedValue({
      track: "M1",
      total_levels: 300,
      completed_levels: 0,
      mastered_levels: 0,
      domains: [
        {
          domain_id: "D1",
          title_zh: "极限",
          title_en: "Limits",
          total_count: 1,
          completed_count: 0,
          levels: [
            {
              level_no: 1,
              code: "D1-001",
              title_zh: "根式有理化极限",
              title_en: "Radical rationalization limit",
              generator_id: "lim_rationalize",
              atlas_kc_id: "u_calc.u01.t02.s1",
              difficulty: 1,
              kaoyan_tracks: ["M1"],
              status: "available",
              best_accuracy_pct: null,
              attempts_count: 0,
              streak: 0,
            },
          ],
        },
      ],
    } as never);
    vi.spyOn(calcDrillApi, "createCalcSession").mockResolvedValue({
      session_token: "cds_test",
      level_no: 1,
      track: "M1",
      domain_id: "D1",
      generator_id: "lim_rationalize",
      atlas_kc_id: "u_calc.u01.t02.s1",
      items: [
        {
          item_index: 0,
          seed: 1,
          prompt_latex: "\\lim_{x \\to 0} \\frac{\\sqrt{9+x}-3}{x}",
          prompt_zh: "计算下列极限的值：",
          hint_zh: "分子分母同乘共轭根式",
          input_kind: "number",
          expected_format_hint_zh: "请输入最简分数或整数",
        },
      ],
    } as never);
    vi.spyOn(calcDrillApi, "gradeCalcAttempt").mockResolvedValue({
      passed: true,
      level_no: 1,
      seed: 1,
      misconception_code: null,
      zero_spoiler_hint_zh: "",
      expected_latex: "\\frac{1}{6}",
      feedback_zh: "计算完全正确！",
      level_progress: {
        status: "completed",
        attempts_count: 1,
        streak: 1,
      },
      mutates_learner_kc_state: false,
    } as never);
    const radarSpy = vi
      .spyOn(calcDrillApi, "fetchCalcWeaknessRadar")
      .mockResolvedValueOnce({
        track: "M1",
        total_attempts: 0,
        overall_accuracy_pct: 0,
        domains: [],
        top_slips: [],
        recommended_levels: [],
      } as never)
      .mockResolvedValueOnce({
        track: "M1",
        total_attempts: 1,
        overall_accuracy_pct: 100,
        domains: [],
        top_slips: [],
        recommended_levels: [],
      } as never);

    function Harness() {
      const [refreshKey, setRefreshKey] = React.useState(0);
      return (
        <>
          <Calc300Arena
            initialLevel={1}
            initialTrack="M1"
            onAttemptGraded={() => setRefreshKey((n) => n + 1)}
          />
          <CalcWeaknessRadar track="M1" refreshKey={refreshKey} />
        </>
      );
    }

    render(<Harness />);
    const input = await screen.findByTestId("calc300-answer-input");
    fireEvent.change(input, { target: { value: "1/6" } });
    fireEvent.click(screen.getByTestId("calc300-submit-btn"));

    const expectedBox = await screen.findByTestId("calc300-expected-latex");
    expect(expectedBox.textContent).toContain("Standard answer:");
    await waitFor(() => {
      expect(radarSpy).toHaveBeenCalledTimes(2);
    });
  });

  it("injects slider focus-scroll guard into KitLab HTML without violating zero-$ or zero-URL CSP", () => {
    const raw = "<!doctype html><html><head></head><body><div class='kit-card'><h1>Title</h1><input type='range'></div></body></html>";
    const enhanced = enhanceWhiteboardKitHtml(raw);
    expect(enhanced).toContain("overflow-x:hidden;scroll-padding-top:16px");
    expect(enhanced).toContain("function pinTop(ev)");
    expect(enhanced).not.toContain("$");
    expect(enhanced).not.toMatch(/https?:\/\//i);
  });
});
