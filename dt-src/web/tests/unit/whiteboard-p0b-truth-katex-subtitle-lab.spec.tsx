import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CausalDependencyTree } from "@/features/whiteboard/charts/CausalDependencyTree";
import {
  formatSvgMathLabel,
  truncateMathSafeLabel,
} from "@/features/whiteboard/lib/exportSvgAsset";
import {
  enhanceWhiteboardKitHtml,
  formatBareSubscriptsToHtml,
} from "@/features/whiteboard/lib/kitLabHtml";
import {
  WhiteboardSubtitleBar,
  resetWhiteboardVoiceCacheForTest,
  resolveSubtitleDisplayText,
  sanitizeSubtitleDisplayText,
} from "@/features/whiteboard/components/WhiteboardSubtitleBar";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import * as wbApi from "@/features/whiteboard/transport/whiteboard-api";
import * as voiceApi from "@/features/settings/transport/voice-quickwin-api";
import type {
  CausalDependencyTreeSpec,
  WhiteboardLessonDeck,
  WhiteboardNarration,
} from "@/features/whiteboard/transport/whiteboard-api";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  resetWhiteboardVoiceCacheForTest();
});

describe("P0-B: CausalDependencyTree KaTeX rendering & zero formula truncation", () => {
  it("renders mixed prose + LaTeX formulas via KaTeX without slicing or leaving raw $/\\xi", () => {
    const spec: CausalDependencyTreeSpec = {
      kind: "causal_dependency_tree",
      title_zh: "拉格朗日中值定理变量关系",
      subtitle_zh: "瞬时变化率与平均变化率",
      orientation: "top_down",
      nodes: [
        {
          id: "node1",
          symbol_latex: "导数 $f'(\\xi)$",
          label_zh: "导数 $f'(\\xi)$",
          role: "dependent",
          level: 0,
        },
        {
          id: "node2",
          symbol_latex: "函数增量 $f(b) - f(a)$",
          label_zh: "函数增量 $f(b) - f(a)$",
          role: "independent",
          level: 1,
        },
        {
          id: "node3",
          symbol_latex: "区间长度 $b - a$",
          label_zh: "区间长度 $b - a$",
          role: "independent",
          level: 1,
        },
      ],
      edges: [
        {
          from: "node1",
          to: "node2",
          edge_latex: "$f'(\\xi) = \\frac{f(b) - f(a)}{b - a}$",
          path_group: "node2",
          tone: "info",
        },
        {
          from: "node1",
          to: "node3",
          edge_label_zh: "除以区间长度",
          path_group: "node3",
          tone: "info",
        },
      ],
    };

    const { container } = render(<CausalDependencyTree spec={spec} />);
    const n1 = screen.getByTestId("wb-causal-node-node1");
    const n2 = screen.getByTestId("wb-causal-node-node2");
    const n3 = screen.getByTestId("wb-causal-node-node3");

    // Authentic KaTeX rendered inside diagram cards with zero KaTeX parse errors
    expect(n1.querySelector(".katex-html")).not.toBeNull();
    expect(n2.querySelector(".katex-html")).not.toBeNull();
    expect(n3.querySelector(".katex-html")).not.toBeNull();
    expect(container.querySelector(".katex-error")).toBeNull();

    // Inspect visible text (excluding hidden KaTeX <annotation encoding="application/x-tex"> MathML)
    const visibleClone = container.cloneNode(true) as HTMLElement;
    visibleClone.querySelectorAll(".katex-mathml").forEach((el) => el.remove());
    const visibleText = visibleClone.textContent ?? "";

    // Zero raw '$' or unrendered '\xi' / '\frac', and full formula intact (no slice(0,14) cut)
    expect(visibleText).not.toContain("$");
    expect(visibleText).not.toContain("\\xi");
    expect(visibleText).not.toContain("\\frac");
    expect(visibleText).toContain("导数");
    expect(visibleText).toContain("ξ");
    expect(visibleText).toContain("函数增量");
    expect(visibleText).toContain("f(a)");
    expect(visibleText).toContain("区间长度");
    expect(visibleText).toContain("b");
    expect(visibleText).toContain("a");
  });

  it("formats mixed SVG math labels cleanly and truncates safely outside brackets", () => {
    expect(formatSvgMathLabel("导数 $f'(\\xi)$")).toBe("导数 f'(ξ)");
    expect(formatSvgMathLabel("函数增量 $f(b) - f(a)$")).toBe("函数增量 f(b) - f(a)");
    expect(formatSvgMathLabel("区间长度 $b - a$")).toBe("区间长度 b - a");
    expect(formatSvgMathLabel("$k_{\\text{割}}$")).toBe("k_{割}");

    const fracLabel = formatSvgMathLabel("$f'(\\xi) = \\frac{f(b) - f(a)}{b - a}$");
    expect(fracLabel).not.toContain("$");
    expect(fracLabel).not.toContain("\\frac");
    expect(fracLabel).toContain("ξ");
    expect(fracLabel).toContain("(f(b) - f(a))/(b - a)");

    const safeTrunc = truncateMathSafeLabel("平均变化率 f'(ξ) = (f(b) - f(a))/(b - a)", 18);
    expect(safeTrunc).not.toMatch(/[_^$\\]$/);
    const opens = (safeTrunc.match(/\(/g) ?? []).length;
    const closes = (safeTrunc.match(/\)/g) ?? []).length;
    expect(opens).toBe(closes);

    // Nested-brace chemistry ions (\mathrm{O^{2-}}, \mathrm{SO_4^{2-}}, \mathrm{Fe^{3+}}) must NEVER leak literal "mathrm"
    for (const chem of [
      "$\\mathrm{O^{2-}}$",
      "$\\mathrm{Fe^{3+}}$",
      "$\\mathrm{SO_4^{2-}}$",
      "$\\mathrm{Fe(OH)_3}$",
      "酸性 $\\mathrm{KMnO_4}$",
    ]) {
      const formatted = formatSvgMathLabel(chem);
      expect(formatted).not.toContain("mathrm");
      expect(formatted).not.toContain("\\");
      expect(formatted).not.toContain("$");
    }
  });

  it("renders mixed CJK + bare LaTeX or bare subscript CausalDependencyTree nodes via KaTeX without raw \\mathrm or underscores", () => {
    const spec: CausalDependencyTreeSpec = {
      kind: "causal_dependency_tree",
      title_zh: "滴定误差与氧化剂关系",
      orientation: "top_down",
      nodes: [
        { id: "n1", symbol_latex: "V_{\\text{标}} 偏小", label_zh: "V_{\\text{标}} 偏小", role: "dependent", level: 0 },
        { id: "n2", symbol_latex: "酸性\\mathrm{KMnO_4}", label_zh: "酸性\\mathrm{KMnO_4}", role: "independent", level: 1 },
        { id: "n3", symbol_latex: "斜率 k_割", label_zh: "斜率 k_割", role: "independent", level: 1 },
      ],
      edges: [
        { from: "n1", to: "n2", path_group: "n2", tone: "info" },
        { from: "n1", to: "n3", path_group: "n3", tone: "info" },
      ],
    };

    const { container } = render(<CausalDependencyTree spec={spec} />);
    expect(screen.getByTestId("wb-causal-node-n1").querySelector(".katex-html")).not.toBeNull();
    expect(screen.getByTestId("wb-causal-node-n2").querySelector(".katex-html")).not.toBeNull();
    expect(screen.getByTestId("wb-causal-node-n3").querySelector(".katex-html")).not.toBeNull();
    expect(container.querySelector(".katex-error")).toBeNull();

    const visibleClone = container.cloneNode(true) as HTMLElement;
    visibleClone.querySelectorAll(".katex-mathml").forEach((el) => el.remove());
    const visibleText = visibleClone.textContent ?? "";
    expect(visibleText).not.toContain("\\mathrm");
    expect(visibleText).not.toContain("\\text");
    expect(visibleText).not.toContain("k_割");
    expect(visibleText).toContain("偏小");
    expect(visibleText).toContain("酸性");
  });
});

describe("P0-B: Subtitle display vs TTS spoken text separation", () => {
  it("renders clean KaTeX subtitle_zh visually while sending spoken_narration_zh exclusively to TTS", () => {
    vi.spyOn(voiceApi, "fetchVoiceCapabilities").mockResolvedValue(null);

    const spokenCalls: string[] = [];
    class MockUtterance {
      text: string;
      lang = "";
      onend: (() => void) | null = null;
      constructor(text: string) {
        this.text = text;
      }
    }
    const speakSpy = vi.fn((u: { text: string }) => {
      spokenCalls.push(u.text);
    });
    const cancelSpy = vi.fn();
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      configurable: true,
      value: MockUtterance,
    });
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: { speak: speakSpy, cancel: cancelSpy },
    });

    const narration: WhiteboardNarration = {
      audio_url: null,
      tts_fallback_mode: "web_speech",
      spoken_narration_zh: "拉格朗日中值定理说明切线斜率等于区间两端点的平均变化率。",
      subtitle_zh: "拉格朗日中值定理：存在 $\\xi\\in(a,b)$ 使 $f'(\\xi)=\\frac{f(b)-f(a)}{b-a}$。",
      duration_ms: 5000,
      captions: [
        {
          cue_id: "f1_cue_1",
          block_id: "f1_board",
          start_ms: 0,
          end_ms: 5000,
          text: "拉格朗日中值定理：存在 $\\xi\\in(a,b)$ 使 $f'(\\xi)=\\frac{f(b)-f(a)}{b-a}$。",
        },
      ],
    };

    render(<WhiteboardSubtitleBar frameId="f1" narration={narration} language="zh" />);

    const caption = screen.getByTestId("wb-subtitle-caption");
    expect(caption.querySelector(".katex")).not.toBeNull();
    expect(caption.textContent).not.toContain("b - a分之");
    expect(caption.textContent).not.toContain("$");

    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    expect(speakSpy).toHaveBeenCalled();
    expect(spokenCalls.join("")).toBe(narration.spoken_narration_zh);
    expect(spokenCalls.join("")).not.toContain("\\frac");
    expect(spokenCalls.join("")).not.toContain("$");
  });

  it("defensively strips oral TTS leaks like 'b - a分之f(b) - f(a)' from subtitle display while keeping normal Chinese fractions", () => {
    const sanitized = sanitizeSubtitleDisplayText(
      "导数 f'(xi) 等于 b - a分之f(b) - f(a)，热量 Q下标吸 占二分之一，样本均值 barX。",
    );
    expect(sanitized).not.toContain("b - a分之");
    expect(sanitized).not.toContain("f'(xi)");
    expect(sanitized).not.toContain("Q下标吸");
    expect(sanitized).not.toContain("barX");
    expect(sanitized).toContain("二分之一");
    expect(sanitized).toContain("\\frac{f(b) - f(a)}{b - a}");

    // Even if a legacy caption cue leaks a TTS string, resolveSubtitleDisplayText prefers clean subtitle_zh
    const legacyNarration: WhiteboardNarration = {
      audio_url: null,
      tts_fallback_mode: "silent_timer",
      spoken_narration_zh: "f'(xi) 等于 b - a分之f(b) - f(a)",
      subtitle_zh: "导数 $f'(\\xi) = \\frac{f(b) - f(a)}{b - a}$",
      duration_ms: 3000,
      captions: [
        {
          cue_id: "c1",
          block_id: "b1",
          start_ms: 0,
          end_ms: 3000,
          text: "f'(xi) 等于 b - a分之f(b) - f(a)",
        },
      ],
    };
    const resolved = resolveSubtitleDisplayText(legacyNarration, legacyNarration.captions[0].text);
    expect(resolved).toBe("导数 $f'(\\xi) = \\frac{f(b) - f(a)}{b - a}$");
  });
});

describe("P0-B: KitLab subscript rendering & 1440x900 anti-clipping", () => {
  it("formats bare subscripts (k_割, x_0, R_外) to HTML <sub> and injects guard-safe CSS/JS idempotently", () => {
    expect(
      formatBareSubscriptsToHtml("割线斜率 k_割 = 0.00，切点 x_0 = 1.0，外阻 R_外 = 5 Ω"),
    ).toBe("割线斜率 k<sub>割</sub> = 0.00，切点 x<sub>0</sub> = 1.0，外阻 R<sub>外</sub> = 5 Ω");

    const rawKit =
      "<!doctype html><html><head><style>.kit-card{padding:8px}</style></head>" +
      "<body><div class='kit-card'><span class='pill lk-kpi'>割线斜率 k_割 = 0.00</span>" +
      "<figcaption>拖动滑块观察 x_0 处切线与割线平行</figcaption></div></body></html>";

    const enhanced = enhanceWhiteboardKitHtml(rawKit);
    expect(enhanced).toContain("<!--wb-p0b-kit-v1-->");
    expect(enhanced).toContain("padding:8px 10px 14px");
    expect(enhanced).toContain("max-height:285px");
    expect(enhanced).toContain(".wb-sub-run");
    expect(enhanced).not.toContain("$");
    expect(enhanced).not.toMatch(/https?:\/\//i);
    // Idempotent
    expect(enhanceWhiteboardKitHtml(enhanced)).toBe(enhanced);

    // Execute the injected subscript script directly against live DOM nodes to prove runtime transformation
    const scriptMatch = enhanced.match(/<script data-wb-p0b='1'>([\s\S]*?)<\/script>/);
    expect(scriptMatch).not.toBeNull();
    const host = document.createElement("div");
    host.innerHTML =
      "<div class='ctrl-bar'><label>动点 <i>x</i><sub>0</sub>: <strong>0.50</strong></label></div>" +
      "<span class='pill lk-kpi'>割线斜率 k_割 = 0.50</span><figcaption>在 x_0 与 R_外 处观察</figcaption>";
    document.body.appendChild(host);
    try {
      const fn = new Function(scriptMatch![1]);
      fn();
      const subs = Array.from(host.querySelectorAll("sub")).map((el) => el.textContent);
      expect(subs).toEqual(["0", "割", "0", "外"]);
      // Verify flex-safe inline wrapper prevents flex gap/height-0 collapse on both k_割 and <i>x</i><sub>0</sub>
      expect(host.querySelector(".lk-kpi .wb-sub-run sub")?.textContent).toBe("割");
      expect(host.querySelector(".ctrl-bar label .wb-sub-run i")?.textContent).toBe("x");
      expect(host.querySelector(".ctrl-bar label .wb-sub-run sub")?.textContent).toBe("0");
      expect(host.textContent).not.toContain("k_割");
      expect(host.textContent).not.toContain("x_0");
    } finally {
      host.remove();
    }
  });

  it("renders pinned KitLab scroll wrapper with bottom clearance (pb-4) and enhanced srcDoc HTML", async () => {
    const rawKit =
      "<!doctype html><html><head></head><body><div class='kit-card'><span class='pill lk-kpi'>k_割 = 1.00</span><figcaption>底栏说明文字</figcaption></div></body></html>";

    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck:p0b:u_calc.u03.t03.s1",
      path_id: "p0b",
      kp_id: "u_calc.u03.t03.s1",
      topic_id: "u_calc.u03.t03",
      subject_id: "u_calc",
      source_mode: "offline_s2d_a3",
      total_frames: 1,
      estimated_minutes: 2,
      pinned_lab: {
        id: "pinned_kit",
        kind: "kit_lab",
        template_id: "ucalc_deriv_tangent_mvt_v1",
        params: {},
        title: "拉格朗日中值定理可视化",
        html: rawKit,
      },
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p1_hook",
          keypoint_zh: "拉格朗日中值定理",
          blocks: [
            {
              id: "f1_head",
              kind: "concept_heading",
              title: "拉格朗日中值定理",
            },
            {
              id: "f1_board",
              kind: "board_markdown",
              markdown: "闭区间 $[a,b]$ 连续、开区间 $(a,b)$ 可导（不要求 $f(a)=f(b)$）。",
            },
          ],
          narration: {
            audio_url: null,
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "切线斜率等于平均变化率。",
            subtitle_zh: "存在 $\\xi\\in(a,b)$ 使 $f'(\\xi)=\\frac{f(b)-f(a)}{b-a}$。",
            duration_ms: 3000,
            captions: [
              {
                cue_id: "f1_c1",
                block_id: "f1_board",
                start_ms: 0,
                end_ms: 3000,
                text: "存在 $\\xi\\in(a,b)$ 使 $f'(\\xi)=\\frac{f(b)-f(a)}{b-a}$。",
              },
            ],
          },
        },
      ],
    };

    vi.spyOn(wbApi, "fetchWhiteboardLessonDeck").mockResolvedValue(deck);
    vi.spyOn(wbApi, "listWhiteboardHighlights").mockResolvedValue([]);
    vi.spyOn(voiceApi, "fetchVoiceCapabilities").mockResolvedValue(null);

    render(<WhiteboardLectureStage pathId="p0b" kpId="u_calc.u03.t03.s1" />);

    const wrapper = await screen.findByTestId("wb-kit-lab-scroll-wrapper");
    expect(wrapper.className).toContain("pb-4");
    expect(wrapper.className).toContain("overscroll-contain");

    const iframe = screen.getByTestId("wb-kit-lab-iframe") as HTMLIFrameElement;
    expect(iframe.getAttribute("srcdoc")).toContain("<!--wb-p0b-kit-v1-->");
  });
});
