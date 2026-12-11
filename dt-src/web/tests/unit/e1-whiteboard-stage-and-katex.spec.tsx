import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import { WhiteboardSubtitleBar } from "@/features/whiteboard/components/WhiteboardSubtitleBar";
import { WhiteboardTutorRail } from "@/features/whiteboard/components/WhiteboardTutorRail";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";

const mocks = vi.hoisted(() => ({
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn(),
  fetchCoreMemoryCard: vi.fn(),
  askWhiteboardBtw: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="mock-md">{content}</div>,
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/features/whiteboard/transport/whiteboard-api", async (orig) => {
  const actual = await orig<typeof import("@/features/whiteboard/transport/whiteboard-api")>();
  return {
    ...actual,
    fetchWhiteboardLessonDeck: mocks.fetchWhiteboardLessonDeck,
    listWhiteboardHighlights: mocks.listWhiteboardHighlights,
    fetchCoreMemoryCard: mocks.fetchCoreMemoryCard,
    saveWhiteboardHighlight: vi.fn().mockResolvedValue({ id: "hl_1" }),
    gradeWhiteboardQuickCheck: vi.fn(),
    askWhiteboardBtw: mocks.askWhiteboardBtw,
  };
});

beforeAll(() => {
  initI18n("zh");
});

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("E1 T4: Whiteboard Stage Refactor, Persistent Visual, Feynman Empty State & Subtitle Voice Hint", () => {
  it("1) suppresses redundant ConceptHeadingBlocks without subtitle, preserves subtitle cards, and renders collapsible persistent_visual on frames without standalone visuals", async () => {
    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_e1_1",
      path_id: "path_chem",
      kp_id: "j_chem.u01.t01.s1",
      subject_id: "j_chem",
      source_mode: "offline_s2d_a3",
      total_frames: 2,
      estimated_minutes: 4,
      persistent_visual: {
        id: "persistent_diag",
        kind: "diagram_svg",
        svg: '<svg viewBox="0 0 120 80"><circle cx="60" cy="40" r="24" /></svg>',
        caption: "二氧化硫核心图解",
        downloadable: true,
      },
      feynman_intuition_zh: "二氧化硫既有氧化性又有还原性。",
      suggested_questions_zh: [
        "为什么 SO2 能使品红褪色？",
        "SO2 与 CO2 如何鉴别？",
        "SO2 漂白和氯水漂白有何区别？",
      ],
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p1_hook",
          keypoint_zh: "核心引入",
          blocks: [
            {
              id: "f1_head_dup",
              kind: "concept_heading",
              title: "二氧化硫的性质",
            },
            {
              id: "f1_head_sub",
              kind: "concept_heading",
              title: "二氧化硫的性质",
              subtitle: "保留带副标题的卡片",
            },
            {
              id: "f1_diag",
              kind: "diagram_svg",
              svg: '<svg viewBox="0 0 120 80"><rect width="100" height="60" /></svg>',
              caption: "第一帧独立图解",
              downloadable: true,
            },
            {
              id: "f1_md",
              kind: "board_markdown",
              markdown: "观察图解中的化合价变化。",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "先看第一帧图解。",
            duration_ms: 3000,
            captions: [],
          },
        },
        {
          frame_id: "f2",
          frame_index: 2,
          lesson_phase: "p2_build",
          keypoint_zh: "化学性质拆解",
          blocks: [
            {
              id: "f2_head_dup_lesson",
              kind: "concept_heading",
              title: "二氧化硫的性质",
            },
            {
              id: "f2_md",
              kind: "board_markdown",
              markdown: "第二帧无独立图表，应展示可折叠主视觉。",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "第二帧梳理核心反应。",
            duration_ms: 3000,
            captions: [],
          },
        },
      ],
    };

    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);
    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "j_chem",
      path_id: "path_chem",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-07T00:00:00Z",
    });

    render(
      <WhiteboardLectureStage
        pathId="path_chem"
        kpId="j_chem.u01.t01.s1"
        kpTitle="二氧化硫的性质"
        subjectId="j_chem"
        language="zh"
      />,
    );

    await screen.findByTestId("whiteboard-lecture-stage");

    // Frame 1: duplicate concept_heading without subtitle matching kpTitle is suppressed; subtitle card stays
    expect(document.getElementById("wb-block-f1_head_dup")).toBeNull();
    expect(document.getElementById("wb-block-f1_head_sub")).not.toBeNull();
    // Frame 1 already has diagram_svg, so persistent_visual panel is NOT duplicated
    expect(screen.queryByTestId("wb-persistent-visual-panel")).toBeNull();

    // Tutor drawer is collapsed by default; opening it reveals Feynman intuition card & 3 suggested pills
    expect(screen.queryByTestId("wb-tutor-drawer")).toBeNull();
    fireEvent.click(screen.getByTestId("wb-tutor-drawer-toggle"));
    expect(await screen.findByTestId("wb-tutor-drawer")).toBeInTheDocument();
    expect(screen.getByTestId("wb-feynman-intuition-card")).toHaveTextContent(
      "二氧化硫既有氧化性又有还原性。",
    );
    expect(screen.getByTestId("wb-suggested-question-0")).toHaveTextContent(
      "为什么 SO2 能使品红褪色？",
    );
    expect(screen.getByTestId("wb-suggested-question-1")).toBeInTheDocument();
    expect(screen.getByTestId("wb-suggested-question-2")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("wb-tutor-drawer-close"));
    expect(screen.queryByTestId("wb-tutor-drawer")).toBeNull();

    // Advance to Frame 2 (no standalone visual): redundant lesson heading suppressed, persistent_visual panel appears
    expect(screen.queryByTestId("wb-next-frame-btn")).toBeNull();
    expect(screen.queryByTestId("wb-prev-frame-btn")).toBeNull();
    expect(screen.queryByTestId("wb-frame-counter")).toBeNull();
    fireEvent.click(screen.getByTestId("wb-subtitle-next-frame-btn"));
    expect(document.getElementById("wb-block-f2_head_dup_lesson")).toBeNull();

    const pvPanel = await screen.findByTestId("wb-persistent-visual-panel");
    expect(pvPanel).toBeInTheDocument();
    expect(screen.getByTestId("wb-persistent-visual-body")).toBeInTheDocument();
    // DiagramSvgFrame inside persistent visual panel renders embedded (no duplicate outer card/title bar)
    const embeddedFrame = screen.getByTestId("diagram-svg-frame");
    expect(embeddedFrame).toHaveAttribute("data-embedded", "true");
    expect(pvPanel.querySelectorAll('[data-testid="diagram-svg-frame"]')).toHaveLength(1);
    expect(embeddedFrame.textContent).not.toContain("二氧化硫核心图解");

    // Toggle collapse/expand
    const pvToggle = screen.getByTestId("wb-persistent-visual-toggle");
    expect(pvToggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(pvToggle);
    expect(pvToggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("wb-persistent-visual-body")).toBeNull();
    fireEvent.click(pvToggle);
    expect(screen.getByTestId("wb-persistent-visual-body")).toBeInTheDocument();
  });

  it("2) WhiteboardTutorRail submits a suggested question pill via askWhiteboardBtw", async () => {
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "u_calc",
      path_id: "path_calc",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-07T00:00:00Z",
    });
    mocks.askWhiteboardBtw.mockResolvedValue({
      answer: "品红褪色体现的是 SO2 的漂白性，加热后可恢复原色。",
      spoiler_guarded: false,
      spoiler_notice: "",
      status: "ok",
      copyable_prompt: "",
      latency_ms: 12,
      source: "prebaked_offline",
      jump_anchor_id: "wb-block-f1_board",
    });

    render(
      <WhiteboardTutorRail
        pathId="path_calc"
        kpId="kp_1"
        currentFrameId="f1"
        currentFrameIndex={1}
        frameContextText="SO2 性质"
        blockAnchorIds={["wb-block-f1_board"]}
        highlights={[]}
        feynmanIntuitionZh="30 秒看懂可逆漂白。"
        suggestedQuestionsZh={[
          "为什么 SO2 能使品红褪色？",
          "边界条件是什么？",
          "常见踩坑有哪些？",
        ]}
        onJumpToAnchor={vi.fn()}
      />,
    );

    const pill0 = screen.getByTestId("wb-suggested-question-0");
    fireEvent.click(pill0);

    await waitFor(() => {
      expect(mocks.askWhiteboardBtw).toHaveBeenCalledWith(
        expect.objectContaining({
          question: "为什么 SO2 能使品红褪色？",
          frame_id: "f1",
        }),
        undefined,
      );
    });

    expect(
      await screen.findByText("品红褪色体现的是 SO2 的漂白性，加热后可恢复原色。"),
    ).toBeInTheDocument();
    // Empty state pills hide once bubbles exist
    expect(screen.queryByTestId("wb-feynman-intuition-card")).toBeNull();
  });

  it("3) WhiteboardSubtitleBar shows restrained warm-gray micro-label linking to /settings/voice when falling back to speechSynthesis", () => {
    const speakMock = vi.fn();
    const cancelMock = vi.fn();
    vi.stubGlobal("speechSynthesis", { speak: speakMock, cancel: cancelMock });
    vi.stubGlobal(
      "SpeechSynthesisUtterance",
      class {
        text: string;
        lang = "";
        onend: (() => void) | null = null;
        constructor(t: string) {
          this.text = t;
        }
      },
    );

    const { rerender } = render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={{
          audio_url: null,
          tts_fallback_mode: "web_speech",
          spoken_narration_zh: "用浏览器基础朗读进行伴学提示。",
          duration_ms: 4000,
          captions: [],
        }}
        language="zh"
      />,
    );

    const hint = screen.getByTestId("wb-web-speech-fallback-hint");
    expect(hint).toHaveTextContent("System basic voice");
    expect(hint).toHaveTextContent("Enable natural voice in Settings");
    const link = screen.getByTestId("wb-web-speech-settings-link");
    expect(link).toHaveAttribute("href", "/settings/voice");
    expect(link.getAttribute("href")).not.toContain("?tab=voice");

    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    expect(speakMock).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("wb-web-speech-fallback-hint")).toBeInTheDocument();

    // Verify ZH localization rendering when app.json ZH bundle includes the T4 keys
    const i18n = initI18n("zh");
    i18n.addResourceBundle(
      "zh",
      "app",
      {
        "whiteboard.webSpeechFallbackPrefix": "系统基础朗读",
        "whiteboard.webSpeechFallbackAction": "去设置开启真人音色",
      },
      true,
      true,
    );
    rerender(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={{
          audio_url: null,
          tts_fallback_mode: "web_speech",
          spoken_narration_zh: "用浏览器基础朗读进行伴学提示。",
          duration_ms: 4000,
          captions: [],
        }}
        language="zh"
      />,
    );
    const zhHint = screen.getByTestId("wb-web-speech-fallback-hint");
    expect(zhHint).toHaveTextContent("系统基础朗读");
    expect(zhHint).toHaveTextContent("去设置开启真人音色");
    expect(screen.getByTestId("wb-web-speech-settings-link")).toHaveAttribute(
      "href",
      "/settings/voice",
    );
  });

  it("4) touched T1/T4 frontend files obey DESIGN.md & strict TypeScript rules (0 dark:, 0 transition-all, 0 #FFDD00, 0 as any / @ts-ignore / @ts-expect-error, 0 bare role=dialog, 0 tiny text)", () => {
    const webRoot = process.cwd();
    const files = [
      "features/whiteboard/transport/whiteboard-api.ts",
      "features/whiteboard/components/WhiteboardLectureStage.tsx",
      "features/whiteboard/components/WhiteboardTutorRail.tsx",
      "features/whiteboard/components/WhiteboardSubtitleBar.tsx",
      "features/whiteboard/charts/FormulaAnatomyCard.tsx",
      "features/whiteboard/charts/FunctionMicroElement.tsx",
    ];
    for (const rel of files) {
      const src = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(src, `${rel} must have 0 dark:`).not.toMatch(/\bdark:/);
      expect(src, `${rel} must have 0 transition-all`).not.toMatch(/\btransition-all\b/);
      expect(src, `${rel} must have 0 #FFDD00`).not.toMatch(/#FFDD00/i);
      expect(src, `${rel} must have 0 as any`).not.toMatch(/\bas\s+any\b/);
      expect(src, `${rel} must have 0 @ts-ignore`).not.toMatch(/@ts-ignore/);
      expect(src, `${rel} must have 0 @ts-expect-error`).not.toMatch(/@ts-expect-error/);
      expect(src, `${rel} must have 0 bare role="dialog"`).not.toMatch(/role=["']dialog["']/);
      expect(src, `${rel} must have 0 tiny text`).not.toMatch(/\btext-\[(?:9|10|11)(?:\.\d+)?px\]/);
      expect(src, `${rel} must have 0 text-muted-foreground/40..75`).not.toMatch(
        /\btext-muted-foreground\/(?:[4-6]\d|7[0-5])\b/,
      );
    }

    const css = fs.readFileSync(path.join(webRoot, "features/whiteboard/whiteboard.css"), "utf8");
    expect(css).not.toMatch(/(?<![\w.-])(?:\d+(?:\.\d+)?|\.\d+)ms\b/);
    expect(css).not.toMatch(/\bwill-change\s*:/);
  });

  it("5) T1 One-Screen Focus: unified bottom bar, drawer Esc/backdrop/pause without Play lockout, quick_check_anchor & template subtitle dedup, and adaptive 2-col vs 1-col layout", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("max-width: 1023px") ? false : false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_t1_focus",
      path_id: "path_math",
      kp_id: "j_math.u01.t02",
      subject_id: "j_math",
      source_mode: "offline_s2d_a3",
      total_frames: 2,
      estimated_minutes: 4,
      feynman_intuition_zh: "绝对值就是数轴上点到原点的距离。",
      suggested_questions_zh: ["负数绝对值怎么求？"],
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p1_hook",
          keypoint_zh: "绝对值概念引入",
          blocks: [
            {
              id: "f1_tpl_head",
              kind: "concept_heading",
              title: "绝对值 · 核心直觉",
              subtitle: "核心直觉与引入动机",
            },
            {
              id: "f1_cited_head",
              kind: "concept_heading",
              title: "绝对值 · 教材原话",
              subtitle: "条件核验",
              citation: { label: "P11" },
            },
            {
              id: "f1_md",
              kind: "board_markdown",
              markdown: "数轴上表示数 $a$ 的点与原点的距离叫做绝对值。",
            },
            {
              id: "f1_qc_anchor",
              kind: "quick_check_anchor",
              check_id: "qc_1",
              prompt: "重复的橙色轻测锚点应被抑制",
            },
            {
              id: "f1_diag",
              kind: "diagram_svg",
              svg: '<svg viewBox="0 0 120 60"><line x1="10" y1="30" x2="110" y2="30" /></svg>',
              caption: "数轴几何图解",
              downloadable: true,
            },
          ],
          quick_check: {
            check_id: "qc_1",
            kc_id: "j_math.u01.t02.k01",
            question_zh: "$|-3|$ 等于多少？",
            expected_answer_canonical: "3",
            accepted_variants: ["3"],
            gentle_nudge_zh: "距离非负。",
            praise_zh: "答对了！",
            anchor_frame_id: "f1",
            anchor_block_id: "f1_qc_anchor",
          },
          narration: {
            tts_fallback_mode: "web_speech",
            spoken_narration_zh: "绝对值表示数轴上的距离。",
            duration_ms: 4000,
            captions: [],
          },
        },
        {
          frame_id: "f2",
          frame_index: 2,
          lesson_phase: "p3_l0_demo",
          keypoint_zh: "纯板书无图帧",
          blocks: [
            {
              id: "f2_md",
              kind: "board_markdown",
              markdown: "无图表帧应居中单栏展示。",
            },
            {
              id: "f2_qc_anchor_fallback",
              kind: "quick_check_anchor",
              check_id: "qc_2",
              prompt: "无 quick_check 对象时的兜底轻测锚点",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "第二帧纯板书总结。",
            duration_ms: 3000,
            captions: [],
          },
        },
      ],
    };

    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);
    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "j_math",
      path_id: "path_math",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-07T00:00:00Z",
    });

    const onEnterPractice = vi.fn();
    render(
      <WhiteboardLectureStage
        pathId="path_math"
        kpId="j_math.u01.t02"
        kpTitle="绝对值"
        subjectId="j_math"
        language="zh"
        onEnterPractice={onEnterPractice}
      />,
    );

    await screen.findByTestId("whiteboard-lecture-stage");

    // 1. Unified single bottom bar: top stepper removed, single stepper lives in wb-subtitle-bar
    expect(screen.queryByTestId("wb-bottom-action-bar")).toBeNull();
    expect(screen.queryByTestId("wb-next-frame-btn")).toBeNull();
    expect(screen.queryByTestId("wb-prev-frame-btn")).toBeNull();
    expect(screen.queryByTestId("wb-frame-counter")).toBeNull();
    expect(screen.getAllByTestId("wb-subtitle-next-frame-btn")).toHaveLength(1);
    const subtitleBar = screen.getByTestId("wb-subtitle-bar");
    expect(subtitleBar).toContainElement(screen.getByTestId("wb-subtitle-frame-counter"));
    expect(screen.getByTestId("wb-subtitle-frame-counter")).toHaveTextContent("1 / 2");
    expect(subtitleBar).toContainElement(screen.getByTestId("wb-enter-practice-cta"));

    // 2. Frame 1 deduplication: template subtitle heading without citation is suppressed; cited heading kept; quick_check_anchor suppressed when quick_check exists
    expect(document.getElementById("wb-block-f1_tpl_head")).toBeNull();
    expect(document.getElementById("wb-block-f1_cited_head")).not.toBeNull();
    expect(document.getElementById("wb-block-f1_qc_anchor")).toBeNull();
    expect(screen.getByTestId("wb-quick-check-card")).toBeInTheDocument();

    // 3. Adaptive 2-column layout when visual exists
    const twoCol = screen.getByTestId("wb-two-col-layout");
    expect(twoCol.className).toContain("lg:grid-cols-12");
    expect(screen.getByTestId("wb-left-zone").className).toContain("lg:col-span-5");
    expect(screen.getByTestId("wb-right-zone").className).toContain("lg:col-span-7");

    // 4. Playback pauses once when tutor drawer opens, and Play button stays usable while drawer is open
    const playBtn = screen.getByTestId("wb-subtitle-play-btn");
    fireEvent.click(playBtn);
    expect(playBtn).toHaveAttribute("aria-label", "Pause narration");
    fireEvent.click(screen.getByTestId("wb-tutor-drawer-toggle"));
    expect(await screen.findByTestId("wb-tutor-drawer")).toBeInTheDocument();
    expect(playBtn).toHaveAttribute("aria-label", "Play narration");
    fireEvent.click(playBtn);
    expect(playBtn).toHaveAttribute("aria-label", "Pause narration");

    // 5. Esc dismisses drawer via registerOverlay, backdrop dismisses drawer
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("wb-tutor-drawer")).toBeNull();

    fireEvent.click(screen.getByTestId("wb-tutor-drawer-toggle"));
    expect(await screen.findByTestId("wb-tutor-drawer")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("wb-tutor-drawer-backdrop"));
    expect(screen.queryByTestId("wb-tutor-drawer")).toBeNull();

    // 6. Frame 2 without visual switches to centered single-column layout and renders quick_check_anchor fallback
    fireEvent.click(screen.getByTestId("wb-subtitle-next-frame-btn"));
    expect(screen.getByTestId("wb-single-col-layout")).toBeInTheDocument();
    expect(screen.queryByTestId("wb-two-col-layout")).toBeNull();
    expect(document.getElementById("wb-block-f2_qc_anchor_fallback")).not.toBeNull();
    expect(screen.getByTestId("wb-subtitle-frame-counter")).toHaveTextContent("2 / 2");
  });

  it("6) E1.5b T3: balanced 2-col formula+kit_lab routing, formula markdown dedup, short-frame centered canvas, unclipped KitLab, single pin, and arrow-key navigation", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      media: "(max-width: 1023px)",
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_e1_5b_t3",
      path_id: "path_math",
      kp_id: "j_math.u01.t02",
      subject_id: "j_math",
      source_mode: "offline_s2d_a3",
      total_frames: 3,
      estimated_minutes: 4,
      persistent_visual: {
        id: "pv_kit",
        kind: "kit_lab",
        template_id: "abs_number_line",
        params: { a: -2, b: 3 },
        title: "绝对值互动实验",
        html: "<div>Interactive Lab</div>",
      },
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p1_hook",
          keypoint_zh: "相反数",
          blocks: [
            {
              id: "f1_anatomy",
              kind: "micro_chart",
              chart_type: "formula_anatomy_card",
              title_zh: "相反数与绝对值结构",
              downloadable: true,
              pinnable: true,
              normalized_spec: {
                kind: "formula_anatomy_card",
                title_zh: "相反数与绝对值结构",
                intuition_one_liner_zh: "相反数互为镜像，绝对值是距离。",
                hero_formula_latex: "a + (-a) = 0, |a| = a \\text{ if } a \\geq 0",
                symbol_breakdowns: [
                  {
                    symbol_latex: "a",
                    role_label_zh: "原数",
                    explanation_zh: "数轴上的任意点。",
                    semantic_tone: "info",
                  },
                ],
              },
            },
            {
              id: "f1_dup_md",
              kind: "board_markdown",
              markdown: "$$a + (-a) = 0$$",
            },
            {
              id: "f1_keep_md",
              kind: "board_markdown",
              markdown: "互为相反数的两个数和为零。",
            },
            {
              id: "f1_kit",
              kind: "kit_lab",
              template_id: "abs_number_line",
              params: { a: -2 },
              title: "相反数数轴实验",
              html: "<div>Frame 1 Lab</div>",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "先看相反数公式拆解和数轴实验。",
            duration_ms: 3000,
            captions: [],
          },
        },
        {
          frame_id: "f2",
          frame_index: 2,
          lesson_phase: "p2_build",
          keypoint_zh: "公式与持久化实验协同",
          blocks: [
            {
              id: "f2_anatomy",
              kind: "micro_chart",
              chart_type: "formula_anatomy_card",
              title_zh: "公式拆解卡",
              downloadable: true,
              pinnable: true,
              normalized_spec: {
                kind: "formula_anatomy_card",
                title_zh: "公式拆解卡",
                intuition_one_liner_zh: "持久实验保留在右栏。",
                hero_formula_latex: "|a| = -a",
                symbol_breakdowns: [
                  {
                    symbol_latex: "|a|",
                    role_label_zh: "距离",
                    explanation_zh: "非负距离。",
                    semantic_tone: "focal",
                  },
                ],
              },
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "第二帧持久实验不该被吞掉。",
            duration_ms: 3000,
            captions: [],
          },
        },
        {
          frame_id: "f3",
          frame_index: 3,
          lesson_phase: "p3_l0_demo",
          keypoint_zh: "几何意义",
          blocks: [
            {
              id: "f3_short_md",
              kind: "board_markdown",
              markdown: "相反数互为镜像，绝对值是距离。",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "第三帧短文本居中展示核心实验。",
            duration_ms: 3000,
            captions: [],
          },
        },
      ],
    };

    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);
    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "j_math",
      path_id: "path_math",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-07T00:00:00Z",
    });

    render(
      <WhiteboardLectureStage
        pathId="path_math"
        kpId="j_math.u01.t02"
        kpTitle="相反数与绝对值"
        subjectId="j_math"
        language="zh"
      />,
    );

    const stage = await screen.findByTestId("whiteboard-lecture-stage");

    // Top bar shows frame title and single stepper + single pin button
    expect(screen.getByTestId("wb-top-frame-title")).toHaveTextContent("相反数");
    expect(stage.querySelectorAll(".wb-viewport-canvas h2")).toHaveLength(0);
    expect(screen.queryByTestId("wb-next-frame-btn")).toBeNull();
    expect(screen.getAllByTestId("wb-pin-frame-btn")).toHaveLength(1);

    // Frame 1: persistent kit_lab activates desktop pinned-lab split (wb-single-col-layout + wb-pinned-lab-panel);
    // formula_anatomy_card routes into the left board column with compact styling
    const leftCol = screen.getByTestId("wb-single-col-layout");
    const pinnedPanel = screen.getByTestId("wb-pinned-lab-panel");
    const formulaCard = await screen.findByTestId("wb-chart-formula_anatomy_card");
    expect(leftCol).toContainElement(formulaCard);
    expect(formulaCard).toHaveAttribute("data-compact", "true");
    expect(pinnedPanel).not.toContainElement(formulaCard);
    expect(screen.queryByTestId("wb-chart-pin-btn")).toBeNull();

    // Duplicate single-line formula board_markdown suppressed; prose markdown kept
    expect(document.getElementById("wb-block-f1_dup_md")).toBeNull();
    expect(document.getElementById("wb-block-f1_keep_md")).not.toBeNull();

    // Pinned KitLab wrapper lives inside wb-pinned-lab-panel with overflow-y-auto and hosts wb-kit-lab-iframe
    const kitWrapper = screen.getByTestId("wb-kit-lab-scroll-wrapper");
    expect(pinnedPanel).toContainElement(kitWrapper);
    expect(kitWrapper).toContainElement(screen.getByTestId("wb-kit-lab-iframe"));
    expect(kitWrapper.className).toContain("overflow-y-auto");

    // Keyboard ArrowRight advances to Frame 2 where pinned lab coexists with formula_anatomy_card
    fireEvent.keyDown(window, { key: "ArrowRight" });
    await waitFor(() => {
      expect(screen.getByTestId("wb-subtitle-frame-counter")).toHaveTextContent("2 / 3");
    });
    expect(screen.getByTestId("wb-single-col-layout")).toContainElement(
      await screen.findByTestId("wb-chart-formula_anatomy_card"),
    );
    expect(screen.getByTestId("wb-pinned-lab-panel")).toContainElement(
      screen.getByTestId("wb-kit-lab-scroll-wrapper"),
    );
    expect(screen.getByTestId("wb-pinned-lab-panel")).toContainElement(
      screen.getByTestId("wb-kit-lab-iframe"),
    );

    // ArrowRight inside an input is ignored
    const tempInput = document.createElement("input");
    document.body.appendChild(tempInput);
    fireEvent.keyDown(tempInput, { key: "ArrowRight" });
    expect(screen.getByTestId("wb-subtitle-frame-counter")).toHaveTextContent("2 / 3");
    tempInput.remove();

    // ArrowRight advances to Frame 3: pinned lab remains open alongside wb-single-col-layout
    fireEvent.keyDown(window, { key: "ArrowRight" });
    await waitFor(() => {
      expect(screen.getByTestId("wb-subtitle-frame-counter")).toHaveTextContent("3 / 3");
    });
    expect(screen.getByTestId("wb-single-col-layout")).toBeInTheDocument();
    expect(document.getElementById("wb-block-f3_short_md")).not.toBeNull();
    expect(screen.queryByTestId("wb-two-col-layout")).toBeNull();
    expect(screen.queryByTestId("wb-centered-visual-layout")).toBeNull();
    expect(screen.getByTestId("wb-pinned-lab-panel")).toContainElement(
      screen.getByTestId("wb-kit-lab-scroll-wrapper"),
    );
    expect(screen.getByTestId("wb-pinned-lab-panel")).toContainElement(
      screen.getByTestId("wb-kit-lab-iframe"),
    );

    // ArrowLeft returns to Frame 2
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    await waitFor(() => {
      expect(screen.getByTestId("wb-subtitle-frame-counter")).toHaveTextContent("2 / 3");
    });
  });
});
