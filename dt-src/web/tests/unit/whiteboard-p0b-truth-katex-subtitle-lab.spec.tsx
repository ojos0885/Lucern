import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CausalDependencyTree } from "@/features/whiteboard/charts/CausalDependencyTree";
import {
  buildMirrorCardSvg,
  formatSvgMathLabel,
  formatSvgTspanMarkup,
  truncateMathSafeLabel,
  wrapTextLines,
} from "@/features/whiteboard/lib/exportSvgAsset";
import { SvgMathTspans } from "@/features/whiteboard/charts/WbChartHeader";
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
    t: (key: string, opts?: { defaultValue?: string; current?: number; total?: number }) =>
      (opts?.defaultValue ?? key)
        .replace("{{current}}", String(opts?.current))
        .replace("{{total}}", String(opts?.total)),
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
  it("keeps both branches of an unlabelled tree in view beside the pinned lab", () => {
    const spec: CausalDependencyTreeSpec = {
      kind: "causal_dependency_tree",
      title_zh: "虚拟筛查记录",
      orientation: "top_down",
      nodes: ["一万人", "患病 100", "未患病 9900", "真阳性 95", "假阳性 99"].map(
        (label, index) => ({
          id: String(index),
          label_zh: label,
          symbol_latex: label,
          role: "dependent" as const,
          level: [0, 1, 1, 2, 2][index],
        }),
      ),
      edges: [
        { from: "0", to: "1" }, { from: "0", to: "2" },
        { from: "1", to: "3" }, { from: "2", to: "4" },
      ],
    };
    render(<CausalDependencyTree spec={spec} />);
    const right = screen.getByTestId("wb-causal-node-2");
    const canvas = right.parentElement!;
    const width = parseFloat(canvas.style.width);
    // 369 px viewport, 10 px padding and one border on each side.
    expect(width).toBeLessThanOrEqual(347);
    expect(canvas.querySelector("svg")?.getAttribute("width")).toBe(String(width));
    expect(right).toHaveTextContent("未患病 9900");
    for (const { id } of spec.nodes) {
      const { left, width: box } = screen.getByTestId("wb-causal-node-" + id).style;
      expect(parseFloat(left)).toBeGreaterThanOrEqual(0);
      expect(parseFloat(left) + parseFloat(box)).toBeLessThanOrEqual(width);
    }
  });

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

  it("braces unbraced CJK subscripts (k_割, R_外, V_标) across formatSvgMathLabel, formatSvgTspanMarkup, and SvgMathTspans", () => {
    expect(formatSvgMathLabel("k_割")).toBe("k_{割}");
    expect(formatSvgMathLabel("R_外")).toBe("R_{外}");
    expect(formatSvgMathLabel("V_标")).toBe("V_{标}");
    expect(formatSvgMathLabel("斜率 k_割 = 0.50，外阻 R_外 与内阻 R_内R_外，滴定 V_标")).toBe(
      "斜率 k_{割} = 0.50，外阻 R_{外} 与内阻 R_{内}R_{外}，滴定 V_{标}",
    );
    // Already-braced and ASCII subscripts remain idempotent
    expect(formatSvgMathLabel("k_{割} 与 x_0")).toBe("k_{割} 与 x_0");

    // Direct formatSvgTspanMarkup must convert k_割 / R_外 / V_标 to <tspan> subscripts with zero literal '_'
    for (const [raw, expectedSub] of [
      ["k_割", "割"],
      ["R_外", "外"],
      ["V_标", "标"],
    ] as const) {
      const markup = formatSvgTspanMarkup(raw);
      expect(markup).toContain(`<tspan dy="0.25em" font-size="0.72em">${expectedSub}</tspan>`);
      expect(markup).not.toContain("_");
      expect(markup).not.toContain("{");
      expect(markup).not.toContain("}");
    }

    // Direct SvgMathTspans JSX component must render CJK subscripts without literal underscores
    const { container } = render(
      <svg>
        <text data-testid="cjk-sub-svg-text">
          <SvgMathTspans text="斜率 k_割，外阻 R_外，标准液 V_标，临界值 F_α" />
        </text>
      </svg>,
    );
    const textEl = screen.getByTestId("cjk-sub-svg-text");
    expect(textEl.textContent).not.toContain("_");
    expect(textEl.textContent).not.toContain("{");
    const subTspans = Array.from(container.querySelectorAll('tspan[font-size="0.72em"]')).map(
      (el) => el.textContent,
    );
    expect(subTspans).toEqual(["割", "外", "标", "α"]);

    // Unbraced Greek subscripts (F_α, t_α/2, z_α) & CJK prose particles (R_外与R_内, k_割等于斜率)
    expect(formatSvgMathLabel("F_α")).toBe("F_{α}");
    expect(formatSvgMathLabel("t_α/2 与 z_α")).toBe("t_{α}/2 与 z_{α}");
    expect(formatSvgTspanMarkup("ANOVA F (F_α=3.00)")).toContain(
      '<tspan dy="0.25em" font-size="0.72em">α</tspan>',
    );
    expect(formatSvgTspanMarkup("ANOVA F (F_α=3.00)")).not.toContain("_");
    expect(formatSvgMathLabel("R_外与R_内")).toBe("R_{外}与R_{内}");
    expect(formatSvgMathLabel("k_割等于斜率")).toBe("k_{割}等于斜率");
    // Genuine multi-char CJK subscripts remain intact
    expect(formatSvgMathLabel("I_半偏 与 E_反应物 与 R_外接")).toBe(
      "I_{半偏} 与 E_{反应物} 与 R_{外接}",
    );
  });

  it("wraps mirror-card SVG lines safely without splitting _{...}, ^{...}, (...), function calls, chemical formulas, or locking on unclosed brackets", () => {
    const samples: Array<[string, number]> = [
      ["导数斜率满足 k_{割} = (f(b) - f(a))/(b - a)，即瞬时变化率等于平均变化率", 16],
      ["硫酸根离子 SO_4^{2-} 与铁离子 Fe^{3+} 发生氧化还原反应", 12],
      ["前缀文本测试 k_{割} 与区间起点 x_0 处可导", 9],
      ["((a+b)+(c+d)+(e+f)) 与后缀说明", 8],
      ["(R_{内} + R_{外})/(k_{割}) 与常规公式对比", 12],
    ];

    for (const [input, maxChars] of samples) {
      const lines = wrapTextLines(input, maxChars, 6);
      expect(lines.length).toBeGreaterThan(0);
      for (const line of lines) {
        expect((line.match(/\{/g) ?? []).length).toBe((line.match(/\}/g) ?? []).length);
        expect((line.match(/\(/g) ?? []).length).toBe((line.match(/\)/g) ?? []).length);
        expect((line.match(/\[/g) ?? []).length).toBe((line.match(/\]/g) ?? []).length);
        expect(line).not.toMatch(/[_^\\]$/);
        expect(line).not.toMatch(/^[_^/]/);
      }
      expect(lines.join(" ")).not.toContain("k_ {");
    }

    // Function calls and chemical formulas must never detach their base from (...)
    expect(wrapTextLines("计算函数值 f(x) 的极值", 7, 4)).toEqual([
      "计算函数值",
      "f(x) 的极",
      "值",
    ]);
    expect(wrapTextLines("铁盐 Fe_2(SO_4)_3 溶液水解", 8, 4)).toEqual([
      "铁盐",
      "Fe_2(SO_4)_3",
      "溶液水解",
    ]);
    expect(wrapTextLines("单个超长公式 Fe_2(SO_4)_3·12H_2O", 8, 4)).toEqual([
      "单个超长公式",
      "Fe_2(SO_4)_3·12H_2O",
    ]);
    expect(truncateMathSafeLabel("计算函数值 f(x) 的极值", 7)).toBe("计算函数值…");

    // Unclosed stray brackets must NOT lock up wrapping or truncation
    const unclosedLines = wrapTextLines(
      "条件 (闭区间连续且后面还有很长很长很长的说明文字超过最大字符数",
      14,
      4,
    );
    expect(unclosedLines.length).toBeGreaterThanOrEqual(2);
    expect(unclosedLines.every((l) => l.length <= 14)).toBe(true);
    const unclosedTrunc = truncateMathSafeLabel("条件 (未闭合括号很长很长很长的说明文字", 12);
    expect(unclosedTrunc.length).toBeLessThanOrEqual(13);
    expect(unclosedTrunc.endsWith("…")).toBe(true);

    // End-to-end mirror card SVG export: CJK subscripts + fractions never leak raw '_' or unbalanced braces
    const { markup } = buildMirrorCardSvg({
      title: "拉格朗日割线斜率 k_割",
      leftTitle: "核心公式",
      leftBody: ["割线斜率 k_割 = (f(b) - f(a))/(b - a) 与外阻 R_外"],
      rightTitle: "符号拆解",
      rightRows: [
        {
          label: "标准液 V_标",
          detail: "当滴定终点前移时 V_标 偏小，硫酸根 SO_4^{2-} 与 k_割 = (f(b) - f(a))/(b - a) 保持完整",
          tone: "focal",
        },
      ],
      footer: "注意区分 R_外 与 V_标 的物理量纲",
    });
    expect(markup).toContain('<tspan dy="0.25em" font-size="0.72em">割</tspan>');
    expect(markup).toContain('<tspan dy="0.25em" font-size="0.72em">外</tspan>');
    expect(markup).toContain('<tspan dy="0.25em" font-size="0.72em">标</tspan>');
    expect(markup).not.toMatch(/k_割|R_外|V_标|_\{|\^\{/);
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
        { id: "n4", symbol_latex: "临界值 F_α", label_zh: "临界值 F_α", role: "independent", level: 1 },
      ],
      edges: [
        { from: "n1", to: "n2", path_group: "n2", tone: "info" },
        { from: "n1", to: "n3", path_group: "n3", tone: "info" },
        { from: "n1", to: "n4", path_group: "n4", tone: "info" },
      ],
    };

    const { container } = render(<CausalDependencyTree spec={spec} />);
    expect(screen.getByTestId("wb-causal-node-n1").querySelector(".katex-html")).not.toBeNull();
    expect(screen.getByTestId("wb-causal-node-n2").querySelector(".katex-html")).not.toBeNull();
    expect(screen.getByTestId("wb-causal-node-n3").querySelector(".katex-html")).not.toBeNull();
    expect(screen.getByTestId("wb-causal-node-n4").querySelector(".katex-html")).not.toBeNull();
    expect(container.querySelector(".katex-error")).toBeNull();

    const visibleClone = container.cloneNode(true) as HTMLElement;
    visibleClone.querySelectorAll(".katex-mathml").forEach((el) => el.remove());
    const visibleText = visibleClone.textContent ?? "";
    expect(visibleText).not.toContain("\\mathrm");
    expect(visibleText).not.toContain("\\text");
    expect(visibleText).not.toContain("k_割");
    expect(visibleText).not.toContain("F_α");
    expect(visibleText).toContain("偏小");
    expect(visibleText).toContain("酸性");
    expect(visibleText).toContain("临界值");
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
    // Scroll the complete inline box. Clipping its paragraph can cut the last bracket.
    expect(caption).not.toHaveClass("overflow-x-clip");
    expect(caption).toHaveClass("overflow-visible");
    expect(screen.getByTestId("wb-subtitle-bar")).toHaveClass("gap-x-5");
    // The qualifier after a formula must wrap instead of disappearing behind an ellipsis.
    expect(caption).not.toHaveClass("whitespace-nowrap");
    expect(caption).not.toHaveClass("text-ellipsis");
    expect(caption).toHaveClass("whitespace-normal", "min-w-min");
    expect(caption.parentElement).toHaveClass("overflow-auto");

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
  it("formats bare subscripts (k_割, x_0, R_外, F_α) to HTML <sub> and injects guard-safe CSS/JS idempotently without nested .wb-sub-run", () => {
    expect(
      formatBareSubscriptsToHtml("割线斜率 k_割 = 0.00，切点 x_0 = 1.0，外阻 R_外 = 5 Ω，临界值 F_α = 3.00"),
    ).toBe(
      "割线斜率 k<sub>割</sub> = 0.00，切点 x<sub>0</sub> = 1.0，外阻 R<sub>外</sub> = 5 Ω，临界值 F<sub>α</sub> = 3.00",
    );

    const rawKit =
      "<!doctype html><html><head><style>.kit-card{padding:8px}</style></head>" +
      "<body><div class='kit-card'><span class='pill lk-kpi'>割线斜率 k_割 = 0.00</span>" +
      "<figcaption>拖动滑块观察 x_0 处切线与割线平行</figcaption></div></body></html>";

    const enhanced = enhanceWhiteboardKitHtml(rawKit);
    expect(enhanced).toContain("<!--wb-p0b-kit-v1-->");
    expect(enhanced).toContain("padding:8px 10px 14px");
    expect(enhanced).toContain("max-height:285px");
    expect(enhanced).toContain(".wb-sub-run");
    expect(enhanced).toContain(".wb-sub-run sup");
    expect(enhanced).not.toContain("$");
    expect(enhanced).not.toMatch(/https?:\/\//i);
    // Idempotent
    expect(enhanceWhiteboardKitHtml(enhanced)).toBe(enhanced);

    // Execute the injected subscript script directly against live DOM nodes — including all 4
    // production flex-container text-node + <sub> templates and <sup> runs — to prove runtime wrapping
    const scriptMatch = enhanced.match(/<script data-wb-p0b='1'>([\s\S]*?)<\/script>/);
    expect(scriptMatch).not.toBeNull();
    const host = document.createElement("div");
    host.innerHTML =
      "<div class='ctrl-bar'>" +
      "<label>动点 <i>x</i><sub>0</sub>: <strong>0.50</strong><input type='range'></label>" +
      "<label for='ec-eps'>介电常数 &epsilon;<sub>r</sub>: <strong id='ec-ev'>4</strong><input id='ec-eps' type='range'></label>" +
      "<label for='hb-rho'>物块密度 &rho;<sub>物</sub>: <strong id='hb-rv'>0.9 g/cm³</strong><input id='hb-rho' type='range'></label>" +
      "</div>" +
      "<span class='lk-kpi' id='icm-k3'>气体/微粒: 22.4 L | 1.0 N<sub>A</sub></span>" +
      "<span class='lk-kpi' id='whd-k1'>测量值 R<sub>测</sub> = 96.7 Ω</span>" +
      "<span class='lk-kpi' id='sup-k1'>浓度 10<sup>-5</sup> mol/L</span>" +
      "<span class='lk-kpi' id='par-k4'>ANOVA F = 17.70 (F_α=3.00)</span>" +
      "<span class='pill lk-kpi' id='raw-k'>割线斜率 k_割 = 0.50</span>" +
      "<figcaption>在 x_0 与 R_外 处观察</figcaption>";
    document.body.appendChild(host);
    try {
      const fn = new Function(scriptMatch![1]);
      fn();
      // Re-run once to prove idempotency (no nested .wb-sub-run)
      fn();

      // Simulate dynamic KitLab DOM append onto an already-wrapped .wb-sub-run container
      const rawK = host.querySelector("#raw-k")!;
      rawK.appendChild(document.createTextNode(" + N"));
      const extraSub = document.createElement("sub");
      extraSub.textContent = "A";
      rawK.appendChild(extraSub);
      fn();

      const subs = Array.from(host.querySelectorAll("sub")).map((el) => el.textContent);
      expect(subs).toEqual(["0", "r", "物", "A", "测", "α", "割", "A", "0", "外"]);
      const sups = Array.from(host.querySelectorAll("sup")).map((el) => el.textContent);
      expect(sups).toEqual(["-5"]);

      // Every flex-container <sub> / <sup> and its adjacent text/<i> base sits inside one flat .wb-sub-run
      expect(host.querySelector("#raw-k .wb-sub-run sub")?.textContent).toBe("割");
      expect(host.querySelector("#par-k4 .wb-sub-run sub")?.textContent).toBe("α");
      expect(host.querySelector("#par-k4")?.textContent).not.toContain("F_α");
      expect(host.querySelector("#icm-k3 > .wb-sub-run")?.textContent).toBe("气体/微粒: 22.4 L | 1.0 NA");
      expect(host.querySelector("#icm-k3 > .wb-sub-run sub")?.textContent).toBe("A");
      expect(host.querySelector("#whd-k1 > .wb-sub-run")?.textContent).toBe("测量值 R测 = 96.7 Ω");
      expect(host.querySelector("#whd-k1 > .wb-sub-run sub")?.textContent).toBe("测");
      expect(host.querySelector("#sup-k1 > .wb-sub-run sup")?.textContent).toBe("-5");

      // Label runs wrap prefix + symbol + sub + colon while leaving <strong> and <input> as direct flex children
      const ecLabel = host.querySelector("label[for='ec-eps']")!;
      expect(ecLabel.querySelector(":scope > .wb-sub-run sub")?.textContent).toBe("r");
      expect(ecLabel.querySelector(":scope > .wb-sub-run")?.textContent?.trim()).toBe("介电常数 εr:");
      expect(ecLabel.querySelector(":scope > strong#ec-ev")?.textContent).toBe("4");
      expect(ecLabel.querySelector(":scope > input#ec-eps")).not.toBeNull();

      const hbLabel = host.querySelector("label[for='hb-rho']")!;
      expect(hbLabel.querySelector(":scope > .wb-sub-run sub")?.textContent).toBe("物");
      expect(hbLabel.querySelector(":scope > .wb-sub-run")?.textContent?.trim()).toBe("物块密度 ρ物:");
      expect(hbLabel.querySelector(":scope > strong#hb-rv")?.textContent).toBe("0.9 g/cm³");

      // Existing <i>x</i><sub>0</sub> label pattern and dynamically merged #raw-k have ZERO nested .wb-sub-run
      expect(host.querySelector(".ctrl-bar label .wb-sub-run i")?.textContent).toBe("x");
      expect(host.querySelector(".ctrl-bar label .wb-sub-run sub")?.textContent).toBe("0");
      expect(host.querySelector(".wb-sub-run .wb-sub-run")).toBeNull();

      expect(host.textContent).not.toContain("k_割");
      expect(host.textContent).not.toContain("x_0");
      expect(host.textContent).not.toContain("F_α");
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

    deck.frames.push({
      ...deck.frames[0], frame_id: "other", frame_index: 2, keypoint_zh: "另一知识点",
    });
    deck.total_frames = 2;
    deck.pinned_lab!.step_keyframes = [
      { frame_index: 1 }, { frame_index: 2, collapsed_by_default: true },
    ];
    vi.spyOn(wbApi, "fetchWhiteboardLessonDeck").mockResolvedValue(deck);
    vi.spyOn(wbApi, "listWhiteboardHighlights").mockResolvedValue([]);
    vi.spyOn(voiceApi, "fetchVoiceCapabilities").mockResolvedValue(null);

    render(<WhiteboardLectureStage pathId="p0b" kpId="u_calc.u03.t03.s1" />);

    const wrapper = await screen.findByTestId("wb-kit-lab-scroll-wrapper");
    expect(wrapper.className).toContain("pb-4");
    expect(wrapper.className).toContain("overscroll-contain");

    const iframe = screen.getByTestId("wb-kit-lab-iframe") as HTMLIFrameElement;
    expect(iframe.getAttribute("srcdoc")).toContain("<!--wb-p0b-kit-v1-->");
    const panel = screen.getByTestId("wb-pinned-lab-panel");
    const toggle = screen.getByTestId("wb-lab-toggle");
    const position = (n: number) => waitFor(() => {
      expect(screen.getByTestId("wb-subtitle-frame-counter")).toHaveTextContent(n + " / 2");
    });
    await position(1);
    expect(panel).toBeVisible();
    const canvas = screen.getByTestId("wb-scrollable-canvas");
    const tools = screen.getByTestId("wb-canvas-tools-row");
    expect(canvas).not.toContainElement(tools);
    expect(tools).toContainElement(await screen.findByTestId("wb-canvas-controls-pill"));
    fireEvent.click(screen.getByTestId("wb-tutor-drawer-toggle"));
    expect(panel).not.toBeVisible();
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(screen.getByTestId("wb-tutor-drawer-backdrop"));
    expect(panel).toBeVisible();
    expect(screen.getByTestId("wb-kit-lab-iframe")).toBe(iframe);
    fireEvent.keyDown(window, { key: "ArrowRight" });
    await position(2);
    expect(panel).not.toBeVisible();
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    await position(1);
    expect(panel).toBeVisible();
    fireEvent.keyDown(window, { key: "ArrowRight" });
    await position(2);
    fireEvent.click(toggle);
    expect(panel).toBeVisible();
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    await position(1);
    fireEvent.keyDown(window, { key: "ArrowRight" });
    await position(2);
    expect(panel).toBeVisible();
    expect(screen.getByTestId("wb-kit-lab-iframe")).toBe(iframe);
  });
});
