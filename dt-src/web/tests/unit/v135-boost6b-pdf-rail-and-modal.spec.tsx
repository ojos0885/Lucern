import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ensureLanguage, initI18n } from "@/i18n/init";
import { WhiteboardPdfReferenceRail } from "@/features/whiteboard/components/WhiteboardPdfReferenceRail";
import { buildOfflineInteractiveHtml } from "@/features/whiteboard/lib/offline-lecture-exporter";
import { CustomLectureHostModal } from "@/features/whiteboard/components/CustomLectureHostModal";
import {
  CustomLectureApiError,
  streamCustomLecture,
  type CustomLectureRequest,
  type CustomLectureResponse,
  type PdfAnchorSpec,
} from "@/features/whiteboard/transport/custom-lecture-api";

const inlineMathControl = vi.hoisted(() => ({ useReal: false }));

vi.mock("@/shared/ui/InlineMathText", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/shared/ui/InlineMathText")>();
  return {
    ...actual,
    InlineMathText: (props: React.ComponentProps<typeof actual.InlineMathText>) =>
      inlineMathControl.useReal
        ? React.createElement(actual.InlineMathText, props)
        : React.createElement("span", null, props.text),
  };
});

beforeAll(async () => {
  await ensureLanguage("zh");
  const inst = initI18n("zh");
  await inst.changeLanguage("zh");
});

beforeEach(() => {
  inlineMathControl.useReal = false;
  vi.clearAllMocks();
});

afterEach(() => {
  inlineMathControl.useReal = false;
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function makeSamplePdfAnchor(): PdfAnchorSpec {
  return {
    material_id: "mat_phys_001",
    page_number: 42,
    excerpt_text: "质量 m = 2 kg 的物块沿倾角 30° 的斜面加速下滑。",
    quote_locator: "ch3.p42.para2",
    title: "高中物理必修一 · 牛顿运动定律",
    frame_page_map: {
      cf1: 42,
      cf2: 43,
      cf3: 44,
    },
  };
}

function makeSampleLecture(
  overrides?: Partial<CustomLectureResponse>,
): CustomLectureResponse {
  return {
    schema_version: 1,
    deck_id: "deck:custom:abcdef123456",
    path_id: "custom:pdf_excerpt",
    kp_id: "custom:pdf_excerpt:abcdef123456",
    source_mode: "offline_compiled",
    total_frames: 3,
    estimated_minutes: 1.5,
    feynman_intuition_zh: "沿斜面正交分解重力即可直接求出加速度。",
    suggested_questions_zh: ["如果斜面粗糙怎么求加速度？"],
    frames: [
      {
        frame_id: "cf1",
        frame_index: 1,
        lesson_phase: "p1_hook",
        keypoint_zh: "破题与条件锁定",
        blocks: [
          {
            id: "cf1_head",
            kind: "concept_heading",
            title: "破题与条件锁定",
            subtitle: "斜面受力分析与加速度",
          },
          {
            id: "cf1_board",
            kind: "board_markdown",
            markdown: "第一幕核心板书：已知质量 m = 2 kg，倾角 30°，取 g = 10 m/s²。",
            tone: "neutral",
          },
        ],
        narration: {
          tts_fallback_mode: "silent_timer",
          spoken_narration_zh: "先锁定已知条件与研究对象。",
          duration_ms: 8000,
          captions: [],
        },
      },
      {
        frame_id: "cf2",
        frame_index: 2,
        lesson_phase: "p2_build",
        keypoint_zh: "核心推导与验算",
        blocks: [
          {
            id: "cf2_head",
            kind: "concept_heading",
            title: "核心推导与验算",
          },
          {
            id: "cf2_board",
            kind: "board_markdown",
            markdown: "第二幕护画布核心板书：沿斜面分力为 10 N，加速度精确值为 5 m/s²。",
            tone: "neutral",
          },
        ],
        narration: {
          tts_fallback_mode: "silent_timer",
          spoken_narration_zh: "沿斜面方向列牛顿第二定律即可求得精确加速度。",
          duration_ms: 9000,
          captions: [],
        },
      },
      {
        frame_id: "cf3",
        frame_index: 3,
        lesson_phase: "p3_l0_demo",
        keypoint_zh: "结论定格与迁移",
        blocks: [
          {
            id: "cf3_head",
            kind: "concept_heading",
            title: "结论定格与迁移",
          },
          {
            id: "cf3_board",
            kind: "board_markdown",
            markdown: "第三幕总结：光滑斜面加速度仅由倾角与重力加速度决定。",
            tone: "pitfall",
          },
        ],
        narration: {
          tts_fallback_mode: "silent_timer",
          spoken_narration_zh: "记住结论，遇到同构变式直接迁移。",
          duration_ms: 7000,
          captions: [],
        },
      },
    ],
    custom_meta: {
      source_kind: "pdf_excerpt",
      pace_mode: "standard",
      language: "zh",
      data_saver_mode: false,
      reasoning_effort_applied: "medium",
      degraded: false,
      degraded_reason: null,
      verified_facts: {
        sympy_verified: true,
        verification_mode: "sympy_verified",
        solver_domain: "physics_mechanics",
        expressions: ["G_\\parallel = 10\\,\\text{N}", "a = 5\\,\\text{m/s}^2"],
        computed_values: { final_answer: "a = 5 m/s²" },
        key_coordinates: [],
        verification_summary: "SymPy 已精确验算：沿斜面分力 10 N，加速度 a = 5 m/s²。",
      },
      pdf_anchor: makeSamplePdfAnchor(),
      closure_seed: {
        wrong_question_capture_ready: true,
        wrong_question_id: null,
        capture_title: "斜面受力分析与加速度",
        capture_summary: "斜面受力分析与加速度 — a = 5 m/s²",
        isomorphic_variant_seed: {
          solver_domain: "physics_mechanics",
          verified_anchor_answer: "a = 5 m/s²",
        },
      },
    },
    ...overrides,
  };
}

describe("v1.3.5 Boost #6B: WhiteboardPdfReferenceRail", () => {
  it("renders highlighted quote, syncs frame page automatically, supports manual page stepping with on-demand loading, and jumps to reader", async () => {
    const onToggleOpen = vi.fn();
    const onOpenInReader = vi.fn();
    const loadPageExcerpt = vi
      .fn()
      .mockResolvedValue({ locator: 44, text: "第 44 页原文：牛顿第二定律的斜面推论与临界角分析。" });

    const { rerender } = render(
      <WhiteboardPdfReferenceRail
        pdfAnchor={makeSamplePdfAnchor()}
        activeFrameId="cf1"
        open={true}
        onToggleOpen={onToggleOpen}
        side="right"
        language="zh"
        onOpenInReader={onOpenInReader}
        loadPageExcerpt={loadPageExcerpt}
      />,
    );

    // 1) Initial anchor page + highlighted quote visible; no eager page fetch needed when excerpt exists
    expect(screen.getByTestId("wb-pdf-rail")).toHaveAttribute("data-side", "right");
    expect(screen.getByTestId("wb-pdf-rail-page-badge")).toHaveTextContent("第 42 页");
    expect(screen.getByTestId("wb-pdf-rail-quote")).toHaveTextContent(
      "质量 m = 2 kg 的物块沿倾角 30° 的斜面加速下滑。",
    );
    expect(loadPageExcerpt).not.toHaveBeenCalled();

    // 2) Switching activeFrameId syncs page automatically when followFramePage is ON (42 -> 43)
    loadPageExcerpt.mockResolvedValueOnce({
      locator: 43,
      text: "第 43 页原文：正交分解的坐标轴选取原则。",
    });
    rerender(
      <WhiteboardPdfReferenceRail
        pdfAnchor={makeSamplePdfAnchor()}
        activeFrameId="cf2"
        open={true}
        onToggleOpen={onToggleOpen}
        side="right"
        language="zh"
        onOpenInReader={onOpenInReader}
        loadPageExcerpt={loadPageExcerpt}
      />,
    );
    expect(screen.getByTestId("wb-pdf-rail-page-badge")).toHaveTextContent("第 43 页");
    await waitFor(() => {
      expect(screen.getByTestId("wb-pdf-rail-page-text")).toHaveTextContent(
        "正交分解的坐标轴选取原则",
      );
    });

    // 3) Manual page stepping (43 -> 44) pauses follow sync and loads page 44 on demand
    fireEvent.click(screen.getByTestId("wb-pdf-rail-next-page"));
    expect(screen.getByTestId("wb-pdf-rail-page-badge")).toHaveTextContent("第 44 页");
    expect(screen.getByTestId("wb-pdf-rail-sync-toggle")).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    await waitFor(() => {
      expect(loadPageExcerpt).toHaveBeenCalledWith(
        "mat_phys_001",
        44,
        expect.any(AbortSignal),
      );
      expect(screen.getByTestId("wb-pdf-rail-page-text")).toHaveTextContent(
        "牛顿第二定律的斜面推论",
      );
    });

    // 4) Jump to reader button emits exact materialId & current page 44
    fireEvent.click(screen.getByTestId("wb-pdf-rail-open-reader-btn"));
    expect(onOpenInReader).toHaveBeenCalledWith({
      materialId: "mat_phys_001",
      pageNumber: 44,
      quoteLocator: "ch3.p42.para2",
    });

    // 5) One-click re-sync returns rail back to active frame page (43)
    fireEvent.click(screen.getByTestId("wb-pdf-rail-resync-btn"));
    expect(screen.getByTestId("wb-pdf-rail-page-badge")).toHaveTextContent("第 43 页");
    expect(screen.getByTestId("wb-pdf-rail-sync-toggle")).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // 6) Collapse button delegates cleanly
    fireEvent.click(screen.getByTestId("wb-pdf-rail-collapse-btn"));
    expect(onToggleOpen).toHaveBeenCalledWith(false);
  });

  it("never statically imports pdfjs-dist or PdfDocumentView (preserves route JS budget)", () => {
    const railSrc = fs.readFileSync(
      path.resolve(
        process.cwd(),
        "features/whiteboard/components/WhiteboardPdfReferenceRail.tsx",
      ),
      "utf8",
    );
    expect(railSrc).not.toMatch(/from\s+["']pdfjs-dist/);
    expect(railSrc).not.toMatch(/from\s+["']@\/components\/reading\/PdfDocumentView/);
    expect(railSrc).not.toMatch(/from\s+["']@\/lib\/reading-api["']/);
  });

  it("supports collapsed state expansion and left-side rail placement", () => {
    const onToggleOpen = vi.fn();
    const { rerender } = render(
      <WhiteboardPdfReferenceRail
        pdfAnchor={makeSamplePdfAnchor()}
        activeFrameId="cf1"
        open={false}
        onToggleOpen={onToggleOpen}
        side="left"
        language="zh"
      />,
    );
    expect(screen.getByTestId("wb-pdf-rail-collapsed")).toHaveAttribute("data-side", "left");
    fireEvent.click(screen.getByTestId("wb-pdf-rail-expand-btn"));
    expect(onToggleOpen).toHaveBeenCalledWith(true);

    rerender(
      <WhiteboardPdfReferenceRail
        pdfAnchor={makeSamplePdfAnchor()}
        activeFrameId="cf1"
        open={true}
        onToggleOpen={onToggleOpen}
        side="left"
        language="zh"
      />,
    );
    expect(screen.getByTestId("wb-pdf-rail")).toHaveAttribute("data-side", "left");
  });
});

describe("v1.3.5 Boost #6B: CustomLectureHostModal Canvas-Guard, Slots & Zero Enum Leakage", () => {
  const baseRequest: CustomLectureRequest = {
    source_kind: "pdf_excerpt",
    question_text: "请结合原书讲解这道斜面受力加速度题。",
    pace_mode: "standard",
    language: "zh",
    pdf_context: {
      material_id: "mat_phys_001",
      page_number: 42,
      excerpt_text: "质量 m = 2 kg 的物块沿倾角 30° 的斜面加速下滑。",
      quote_locator: "ch3.p42.para2",
      title: "高中物理必修一 · 牛顿运动定律",
    },
  };

  it("100% preserves already rendered canvas when Regenerate hits HTTP 429 or Pace Switch hits network failure", async () => {
    const initialLecture = makeSampleLecture();
    const compileMock = vi
      .fn()
      .mockRejectedValueOnce(
        new CustomLectureApiError("Rate limited (429)", {
          kind: "rate_limited_429",
          status: 429,
        }),
      )
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));

    render(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={initialLecture}
        useStreaming={false}
        compileLectureFn={compileMock}
        loadPageExcerpt={vi.fn().mockResolvedValue({ locator: 43, text: "第43页原文" })}
      />,
    );

    // Navigate to Frame 2 so we verify BOTH lecture content AND frame position survive errors
    fireEvent.click(screen.getByTestId("custom-lecture-frame-tab-2"));
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveAttribute(
      "data-frame-id",
      "cf2",
    );
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveTextContent(
      "第二幕护画布核心板书：沿斜面分力为 10 N，加速度精确值为 5 m/s²。",
    );
    // Side-by-side PDF rail followed cf2 -> page 43
    expect(screen.getByTestId("wb-pdf-rail-page-badge")).toHaveTextContent("第 43 页");

    // 1) Click Regenerate -> triggers HTTP 429
    fireEvent.click(screen.getByTestId("custom-lecture-regenerate-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("custom-lecture-guard-banner")).toBeInTheDocument();
    });
    // CRITICAL ASSERTION: Canvas 100% preserved on Frame 2, NOT cleared!
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveAttribute(
      "data-frame-id",
      "cf2",
    );
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveTextContent(
      "第二幕护画布核心板书：沿斜面分力为 10 N，加速度精确值为 5 m/s²。",
    );
    expect(screen.getByTestId("custom-lecture-guard-banner")).toHaveTextContent("保留");

    // 2) Switch Pace to Socratic -> triggers Network error
    fireEvent.click(screen.getByTestId("custom-lecture-pace-socratic"));
    await waitFor(() => {
      expect(compileMock).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("custom-lecture-guard-banner")).toHaveTextContent(
        "网络请求失败",
      );
    });
    // CRITICAL ASSERTION: Canvas STILL 100% preserved AND active pace reverted honestly to standard!
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveTextContent(
      "第二幕护画布核心板书：沿斜面分力为 10 N，加速度精确值为 5 m/s²。",
    );
    expect(screen.getByTestId("custom-lecture-pace-standard")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByTestId("custom-lecture-pace-socratic")).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("leaks ZERO internal enum identifiers or internal IDs in Chinese UI across verified & conceptual states", () => {
    const lecture = makeSampleLecture({
      custom_meta: {
        ...makeSampleLecture().custom_meta,
        degraded: true,
        degraded_reason: "rate_limited_429",
      },
    });
    const { container } = render(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={lecture}
        useStreaming={false}
        compileLectureFn={vi.fn()}
      />,
    );

    const visibleText = container.textContent ?? "";
    const forbiddenTokens = [
      "fast_45s",
      "standard",
      "socratic",
      "photo_problem",
      "wrong_question",
      "pdf_excerpt",
      "free_question",
      "p1_hook",
      "p2_build",
      "p3_l0_demo",
      "sympy_verified",
      "rate_limited_429",
      "no_llm_configured",
      "offline_compiled",
      "cloud_llm_stream",
      "physics_mechanics",
      "deck:custom:",
      "custom:pdf_excerpt",
      "ch3.p42.para2",
    ];
    for (const token of forbiddenTokens) {
      expect(visibleText).not.toContain(token);
    }
    expect(visibleText).toContain("原书选段");
    expect(visibleText).toContain("45秒速通");
    expect(visibleText).toContain("标准推导");
    expect(visibleText).toContain("启发引导");
    expect(visibleText).toContain("SymPy 已验算");
  });

  it("honestly displays conceptual badge (never SymPy verified) when sympy_verified=false, and wires all 3 integration slots", () => {
    const conceptualLecture = makeSampleLecture({
      custom_meta: {
        ...makeSampleLecture().custom_meta,
        source_kind: "free_question",
        pdf_anchor: null,
        verified_facts: {
          sympy_verified: false,
          verification_mode: "conceptual",
          solver_domain: "conceptual",
          expressions: [],
          computed_values: {},
          key_coordinates: [],
          verification_summary: "纯概念问题，按概念推导模式编译。",
        },
      },
    });

    // 1) Default badge honesty check
    const { unmount } = render(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={{ source_kind: "free_question", question_text: "什么是惯性？", language: "zh" }}
        initialLecture={conceptualLecture}
      />,
    );
    const badge = screen.getByTestId("custom-lecture-verification-badge");
    expect(badge).toHaveAttribute("data-verified", "false");
    expect(badge).toHaveTextContent("概念推导");
    expect(badge).not.toHaveTextContent("SymPy 已验算");
    unmount();

    // 2) Custom slots (#6A subtitle bar, #6C closure footer & verification badge)
    render(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={{ source_kind: "free_question", question_text: "什么是惯性？", language: "zh" }}
        initialLecture={conceptualLecture}
        renderVerificationBadge={({ verifiedFacts }) => (
          <span data-testid="slot-badge">
            {verifiedFacts.sympy_verified ? "VERIFIED" : "HONEST_CONCEPT"}
          </span>
        )}
        renderSubtitleBar={({ frameIndex, totalFrames }) => (
          <div data-testid="slot-subtitle">{`Slot6A ${frameIndex}/${totalFrames}`}</div>
        )}
        renderClosureFooter={({ closureSeed }) => (
          <div data-testid="slot-closure">{`Slot6C ${closureSeed.capture_title}`}</div>
        )}
      />,
    );
    expect(screen.getByTestId("slot-badge")).toHaveTextContent("HONEST_CONCEPT");
    expect(screen.getByTestId("slot-subtitle")).toHaveTextContent("Slot6A 1/3");
    expect(screen.queryByTestId("slot-closure")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("custom-lecture-frame-tab-3"));
    expect(screen.getByTestId("custom-lecture-canvas")).toContainElement(
      screen.getByTestId("custom-lecture-closure-slot"),
    );
    expect(screen.getByTestId("slot-closure")).toHaveTextContent(
      "Slot6C 斜面受力分析与加速度",
    );
  });

  it("parses SSE streamCustomLecture events in strict order and maps HTTP 429 to CustomLectureApiError", async () => {
    const lecture = makeSampleLecture();
    const sseBody = [
      `event: verified_facts\ndata: ${JSON.stringify(lecture.custom_meta.verified_facts)}\n\n`,
      `event: frame_ready\ndata: ${JSON.stringify({
        frame_index: 1,
        total_frames: 3,
        is_first_frame: true,
        frame: lecture.frames[0],
      })}\n\n`,
      `event: done\ndata: ${JSON.stringify(lecture)}\n\n`,
    ].join("");

    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(sseBody));
        controller.close();
      },
    });
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          new Response(stream, {
            status: 200,
            headers: { "Content-Type": "text/event-stream" },
          }),
        )
        .mockResolvedValueOnce(
          new Response(JSON.stringify({ detail: "Too Many Requests" }), {
            status: 429,
            headers: { "Retry-After": "12" },
          }),
        ),
    );

    const seen: string[] = [];
    const res = await streamCustomLecture(baseRequest, {
      onVerifiedFacts: () => seen.push("verified_facts"),
      onFrameReady: (ev) => seen.push(`frame_ready:${ev.frame_index}`),
      onDone: () => seen.push("done"),
    });
    expect(seen).toEqual(["verified_facts", "frame_ready:1", "done"]);
    expect(res?.deck_id).toBe(lecture.deck_id);

    await expect(streamCustomLecture(baseRequest)).rejects.toMatchObject({
      name: "CustomLectureApiError",
      kind: "rate_limited_429",
      status: 429,
      retryAfterSec: 12,
    });
  });

  it.each([
    ["same-line dollars", "$$", "$$"],
    ["separate dollars", "$$\n", "\n$$"],
    ["same-line brackets", "\\[", "\\]"],
    ["separate brackets", "\\[\n", "\n\\]"],
  ])("renders the final derivation as display math (%s)", async (_, open, close) => {
    inlineMathControl.useReal = true;
    const aligned = String.raw`\begin{aligned}
\lim_{x\to0}\frac{\int_0^x t^3\,dt}{x^4} &= \lim_{x\to0}\frac{x^4/4}{x^4}\\
&= \frac14
\end{aligned}`;
    const transfer = String.raw`\lim_{x\to0}\frac{x^4/4+O(x^6)}{x^3}=\lim_{x\to0}\left(\frac{x}4+O(x^3)\right)=0`;
    const markdown = [
      "### 收束", open + aligned + close, "若分母改为 $x^3$：", open + transfer + close, "再核对阶数。",
    ].join("\n");
    const lecture = makeSampleLecture({
      frames: [{
        ...makeSampleLecture().frames[0],
        blocks: [{ id: "cf1_board", kind: "board_markdown", markdown, tone: "neutral" }],
      }],
    });
    render(
      <CustomLectureHostModal
        open
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={lecture}
        useStreaming={false}
      />,
    );
    const board = await screen.findByTestId("custom-lecture-board-cf1_board");
    const shown = board.cloneNode(true) as HTMLElement;
    shown.querySelectorAll(".katex").forEach((node) => node.remove());
    expect(shown.textContent).not.toMatch(/\$\$|\\(?:begin|end|lim|frac|\[|\])/);
    expect(shown).toHaveTextContent("再核对阶数。");
    expect(board.querySelectorAll(".katex-display")).toHaveLength(2);
    expect(board.querySelector(".dt-math-error,.katex-error")).toBeNull();
  });

  it.each(["因为不同，所以都可以", "先核对相消后保留的阶数。"])(
    "lets an open response compare the reasoning without grading the prose (%s)",
    (answer) => {
      const test = makeSampleLecture();
      const frame = test.frames[0];
      test.custom_meta.closure_seed.capture_title = " ";
      test.frames = [frame];
      test.total_frames = 1;
      frame.quick_check = {
        check_id: "explain", kc_id: "id", anchor_frame_id: frame.frame_id, anchor_block_id: "cf1_board",
        question_zh: "加减时能否直接替换等价无穷小？",
        expected_answer_canonical: "先核对相消后保留的阶数。",
        accepted_variants: [], sympy_expr: " ", must_include_any: [["因为"]],
        praise_zh: "自动通过", gentle_nudge_zh: "",
        solution_markdown: "检查被消去的首项。",
      };
      render(<CustomLectureHostModal open onClose={vi.fn()} initialLecture={test}
        request={{ ...baseRequest, question_text: " " }} useStreaming={false} />);
      const dialog = screen.getByTestId("custom-lecture-host-modal");
      const label = document.getElementById(dialog.getAttribute("aria-labelledby")!);
      expect(label?.textContent?.trim()).toBeTruthy();
      expect(dialog).toHaveAccessibleName(/定制白板讲题剧场/);
      const input = screen.getByLabelText("快检答案输入");
      fireEvent.change(input, { target: { value: answer } });
      fireEvent.submit(input.closest("form")!);
      const feedback = screen.getByText(/暂不自动判分/);
      expect(feedback).toHaveAttribute("role", "status");
      expect(dialog).not.toHaveTextContent(/自动通过|相消后|被消去/);
      const toggle = screen.getByTestId("custom-check-review");
      fireEvent.click(toggle);
      expect(dialog).toHaveTextContent("先核对相消后保留的阶数。");
      expect(dialog).toHaveTextContent("检查被消去的首项。");
      fireEvent.change(input, { target: { value: "再想想" } });
      expect(dialog).not.toHaveTextContent(/暂不自动判分|相消后|被消去/);
      expect(toggle).toHaveAttribute("aria-expanded", "false");
    },
  );

  it.each(["cached", "new"])("guards %s transfer checks, including captions, grading and offline review", (kind) => {
    const stem = "\\lim_{x\\to0}\\frac{\\int_0^x(e^t-1)dt}{x^2}";
    const worked = "$$" + stem + "\\stackrel{洛}{=}\\lim_{x\\to0}\\frac{e^x-1}{2x}=\\frac{1}{2}$$";
    const test = makeSampleLecture();
    test.custom_meta.closure_seed.capture_title = "再替换";
    test.custom_meta.closure_seed.capture_summary = "得出 1/2";
    test.custom_meta.verified_facts.verification_summary = "结果 1/2";
    const frame = test.frames[0];
    test.total_frames = 1;
    test.frames = [frame];
    frame.keypoint_zh = "核对结果 1/2";
    frame.narration = {
      ...frame.narration, spoken_narration_zh: "剧透 1/2", subtitle_zh: "剧透 1/2", audio_url: "old.wav",
      captions: [{ cue_id: "cue", block_id: "cf1_board", text: "剧透 1/2", start_ms: 0, end_ms: 7000 }],
    };
    frame.blocks = [{ id: "cf1_board", kind: "board_markdown", markdown: worked, tone: "neutral" }];
    frame.quick_check = {
      check_id: "check", kc_id: "id", anchor_frame_id: frame.frame_id, anchor_block_id: "cf1_board",
      question_zh: (kind === "new" ? "$" + stem + "$\n" : "") + "该极限是多少？",
      expected_answer_canonical: "\\frac{1}{2}", accepted_variants: [], praise_zh: "答对了。",
      gentle_nudge_zh: "先找最低次项。", solution_markdown: kind === "new" ? worked : null,
    };
    const { container } = render(<CustomLectureHostModal open onClose={vi.fn()}
      request={{ ...baseRequest, question_text: "先求导，再替换。" }} initialLecture={test} useStreaming={false}
      renderSubtitleBar={({ frame: live }) => <div>{JSON.stringify(live.narration)}</div>} />);
    const dialog = screen.getByTestId("custom-lecture-host-modal");
    expect(dialog).toHaveAccessibleName(/定制白板讲题剧场.*先求导，再替换/);
    const closed = () => {
      expect(dialog.textContent).not.toMatch(/剧透|old.wav|1\/2|frac\{1\}\{2\}|stackrel/);
      expect(container.querySelector("[data-wb-answer]")).toBeNull();
      expect(screen.queryByTestId("custom-lecture-closure-slot")).toBeNull();
      expect(screen.getByTestId("custom-lecture-quick-check").textContent).toContain(stem);
    };
    closed();
    const input = screen.getByLabelText("快检答案输入");
    fireEvent.change(input, { target: { value: "1/3" } });
    fireEvent.submit(input.closest("form")!);
    expect(dialog).toHaveTextContent("先找最低次项。");
    closed();
    const toggle = screen.getByTestId("custom-check-review");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(container.querySelector("[data-wb-answer]")?.textContent).toContain("stackrel");
    fireEvent.click(toggle);
    closed();
    fireEvent.change(input, { target: { value: "1/2" } });
    fireEvent.submit(input.closest("form")!);
    expect(dialog).toHaveTextContent("答对了。");
    expect(screen.getByTestId("custom-lecture-closure-slot")).toBeVisible();
    fireEvent.change(input, { target: { value: "1" } });
    closed();
    const html = buildOfflineInteractiveHtml(test);
    const offline = new DOMParser().parseFromString(html, "text/html");
    const scene = JSON.parse(offline.querySelector("#lucern-offline-scene")!.textContent!);
    const { quick_check: privateCheck, ...visible } = scene.frames[0];
    expect(privateCheck.solution).toContain("stackrel");
    expect(privateCheck.question).toContain(stem);
    expect(JSON.stringify(visible)).not.toMatch(/剧透|old.wav|1\/2|stackrel/);
    expect(html).toContain('document.createElement("details")');
    expect(frame.narration.audio_url).toBe("old.wav");
  });

  it("renders single-newline ### headings/lists without raw hashes, syncs native <dialog> close, retries failed pace, and aborts stale rapid pace switches", async () => {
    const onClose = vi.fn();
    const mdLecture = makeSampleLecture({
      frames: [
        {
          ...makeSampleLecture().frames[0],
          blocks: [
            {
              id: "cf1_board",
              kind: "board_markdown",
              markdown: "### 导数与极值点精确推导\n1. **原函数**：f(x)=x^3-3x^2+2\n- $x=0$ 极大值",
              tone: "neutral",
            },
          ],
          quick_check: {
            check_id: "cf1_qc_deriv",
            kc_id: "custom:free_question:123",
            question_zh: "10 秒快检：一阶导数 f'(x) 等于什么？",
            expected_answer_canonical: "3*x**2 - 6*x",
            accepted_variants: ["3x^2-6x"],
            sympy_expr: "3*x**2 - 6*x",
            praise_zh: "完全正确！",
            gentle_nudge_zh: "再核对一下幂函数求导。",
            anchor_frame_id: "cf1",
            anchor_block_id: "cf1_board",
          },
        },
      ],
    });

    const socraticLecture = makeSampleLecture({
      deck_id: "deck:custom:socratic999",
      custom_meta: {
        ...makeSampleLecture().custom_meta,
        pace_mode: "socratic",
      },
    });

    const deferredFirst: { resolve: ((v: CustomLectureResponse) => void) | null } = {
      resolve: null,
    };
    const compileMock = vi
      .fn()
      // 1st click (socratic) -> fails with 429
      .mockRejectedValueOnce(
        new CustomLectureApiError("Rate limited (429)", {
          kind: "rate_limited_429",
          status: 429,
        }),
      )
      // 2nd click (banner Retry) -> succeeds and MUST have requested socratic!
      .mockResolvedValueOnce(socraticLecture)
      // 3rd click (fast_45s) -> stays slow/in-flight while 4th click (standard) finishes first
      .mockImplementationOnce(
        () =>
          new Promise<CustomLectureResponse>((resolve) => {
            deferredFirst.resolve = resolve;
          }),
      )
      .mockResolvedValueOnce(makeSampleLecture({ deck_id: "deck:custom:std_final" }));

    render(
      <CustomLectureHostModal
        open={true}
        onClose={onClose}
        request={baseRequest}
        initialLecture={mdLecture}
        useStreaming={false}
        compileLectureFn={compileMock}
      />,
    );

    expect(document.querySelector("[data-wb-answer]")).toBeNull();
    expect(screen.getByTestId("custom-lecture-canvas")).not.toHaveTextContent("极大值");

    // 2) InlineQuickCheckCard accepts human-typed notation like "f'(x) = 3x² - 6x"
    const qcInput = screen.getByLabelText("快检答案输入");
    fireEvent.change(qcInput, { target: { value: "f'(x) = 3x² - 6x" } });
    fireEvent.submit(qcInput.closest("form")!);
    expect(screen.getByTestId("custom-lecture-quick-check")).toHaveTextContent("完全正确！");

    // The original board, with its headings and lists, is available after checking.
    const board = document.querySelector("[data-wb-answer]")!;
    expect(board.querySelector("h3")).toHaveTextContent("导数与极值点精确推导");
    expect(board.textContent).not.toContain("###");
    expect(board.querySelector("ol")).not.toBeNull();
    expect(board.querySelector("ul")).not.toBeNull();

    // 3) Switching to socratic fails 429 -> clicking banner Retry MUST retry socratic (not reverted standard!)
    fireEvent.click(screen.getByTestId("custom-lecture-pace-socratic"));
    await waitFor(() => {
      expect(screen.getByTestId("custom-lecture-guard-banner")).toBeInTheDocument();
    });
    expect(screen.getByTestId("custom-lecture-pace-standard")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByTestId("custom-lecture-banner-retry-btn"));
    await waitFor(() => {
      expect(compileMock).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("custom-lecture-pace-socratic")).toHaveAttribute("aria-pressed", "true");
    });
    expect(compileMock.mock.calls[1][0].pace_mode).toBe("socratic");

    // 4) Rapid pace switching mid-flight aborts stale request so old response cannot overwrite newer one
    fireEvent.click(screen.getByTestId("custom-lecture-pace-fast_45s"));
    const firstSignal = compileMock.mock.calls[2][1]?.signal as AbortSignal | undefined;
    fireEvent.click(screen.getByTestId("custom-lecture-pace-standard"));
    expect(firstSignal?.aborted).toBe(true);
    await waitFor(() => {
      expect(screen.getByTestId("custom-lecture-pace-standard")).toHaveAttribute("aria-pressed", "true");
    });
    // Resolve stale first request late -> MUST be ignored
    deferredFirst.resolve?.(
      makeSampleLecture({
        deck_id: "deck:custom:stale_fast",
        custom_meta: { ...makeSampleLecture().custom_meta, pace_mode: "fast_45s" },
      }),
    );
    await new Promise((r) => setTimeout(r, 10));
    expect(screen.getByTestId("custom-lecture-pace-standard")).toHaveAttribute("aria-pressed", "true");

    // 5) Native <dialog> uses open:flex (not unconditional flex) and syncs native close event to onClose
    const dialogEl = screen.getByTestId("custom-lecture-host-modal");
    expect(dialogEl.className).toContain("open:flex");
    expect(dialogEl.className.split(/\s+/)).not.toContain("flex");
    fireEvent(dialogEl, new Event("close"));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("scopes WhiteboardPdfReferenceRail load errors per page so stepping back to a cached page shows text instead of stale error", async () => {
    const loadPageExcerpt = vi
      .fn()
      .mockResolvedValueOnce({ locator: 43, text: "第 43 页缓存原文：合力决定加速度。" })
      .mockRejectedValueOnce(new Error("page 44 fetch failed"));

    render(
      <WhiteboardPdfReferenceRail
        pdfAnchor={makeSamplePdfAnchor()}
        activeFrameId="cf2"
        open={true}
        onToggleOpen={vi.fn()}
        language="zh"
        loadPageExcerpt={loadPageExcerpt}
      />,
    );

    // Page 43 loads and caches cleanly
    await waitFor(() => {
      expect(screen.getByTestId("wb-pdf-rail-page-text")).toHaveTextContent("合力决定加速度");
    });

    // Step to page 44 -> fails and shows page 44 error
    fireEvent.click(screen.getByTestId("wb-pdf-rail-next-page"));
    await waitFor(() => {
      expect(screen.getByTestId("wb-pdf-rail-error")).toBeInTheDocument();
    });

    // Step back to cached page 43 -> error MUST disappear and cached text MUST show!
    fireEvent.click(screen.getByTestId("wb-pdf-rail-prev-page"));
    expect(screen.queryByTestId("wb-pdf-rail-error")).not.toBeInTheDocument();
    expect(screen.getByTestId("wb-pdf-rail-page-text")).toHaveTextContent("合力决定加速度");
  });

  it("loads anchor page text exactly once without self-aborting, hides load button on error, and caches empty extracted pages", async () => {
    const signals: AbortSignal[] = [];
    const loadPageExcerpt = vi.fn(
      async (_materialId: string, pageNumber: number, signal?: AbortSignal) => {
        if (signal) signals.push(signal);
        if (pageNumber === 42) {
          return { locator: 42, text: "第 42 页完整原文：质量 m = 2 kg 的物块。" };
        }
        if (pageNumber === 43) {
          return { locator: 43, text: "   \n43\n   " };
        }
        throw new Error("page 44 failed");
      },
    );

    render(
      <WhiteboardPdfReferenceRail
        pdfAnchor={makeSamplePdfAnchor()}
        activeFrameId="cf1"
        open={true}
        onToggleOpen={vi.fn()}
        language="zh"
        loadPageExcerpt={loadPageExcerpt}
      />,
    );

    // 1) Clicking load-page-btn on anchor page calls loadPageExcerpt EXACTLY ONCE with non-aborted signal
    expect(loadPageExcerpt).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("wb-pdf-rail-load-page-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("wb-pdf-rail-page-text")).toHaveTextContent(
        "第 42 页完整原文",
      );
    });
    expect(loadPageExcerpt).toHaveBeenCalledTimes(1);
    expect(loadPageExcerpt).toHaveBeenCalledWith(
      "mat_phys_001",
      42,
      expect.any(AbortSignal),
    );
    expect(signals[0]?.aborted).toBe(false);
    expect(screen.queryByTestId("wb-pdf-rail-load-page-btn")).not.toBeInTheDocument();

    // 2) Empty extracted page ("") is treated as cached (not uncached) and hides load button
    fireEvent.click(screen.getByTestId("wb-pdf-rail-next-page"));
    await waitFor(() => {
      expect(screen.getByTestId("wb-pdf-rail-page-empty")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("wb-pdf-rail-load-page-btn")).not.toBeInTheDocument();
    expect(loadPageExcerpt).toHaveBeenCalledTimes(2);

    // 3) Error page shows retry button ONLY (never both load-page-btn and retry-btn simultaneously)
    fireEvent.click(screen.getByTestId("wb-pdf-rail-next-page"));
    await waitFor(() => {
      expect(screen.getByTestId("wb-pdf-rail-error")).toBeInTheDocument();
    });
    expect(screen.getByTestId("wb-pdf-rail-retry-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("wb-pdf-rail-load-page-btn")).not.toBeInTheDocument();

    // 4) Stepping back to empty cached page 43 MUST NOT trigger a redundant fetch
    fireEvent.click(screen.getByTestId("wb-pdf-rail-prev-page"));
    expect(screen.getByTestId("wb-pdf-rail-page-empty")).toBeInTheDocument();
    expect(loadPageExcerpt).toHaveBeenCalledTimes(3);
  });

  it("preserves partial streamingFrames on mid-stream failure and cleanly replaces them on the first fresh frame of retry", async () => {
    const base = makeSampleLecture();
    const oldFrame1 = {
      ...base.frames[0],
      frame_id: "old_cf1",
      keypoint_zh: "旧尝试第1幕",
      blocks: [
        {
          id: "old_b1",
          kind: "board_markdown" as const,
          markdown: "旧流第一幕内容：已渲染并需保留",
          tone: "neutral" as const,
        },
      ],
    };
    const oldFrame2 = {
      ...base.frames[1],
      frame_id: "old_cf2",
      keypoint_zh: "旧尝试第2幕",
      blocks: [
        {
          id: "old_b2",
          kind: "board_markdown" as const,
          markdown: "旧流第二幕内容：绝不能混入新重试",
          tone: "neutral" as const,
        },
      ],
    };
    const newFrame1 = {
      ...base.frames[0],
      frame_id: "new_cf1",
      keypoint_zh: "新重试第1幕",
      blocks: [
        {
          id: "new_b1",
          kind: "board_markdown" as const,
          markdown: "新重试第一幕内容：干净替换旧流",
          tone: "neutral" as const,
        },
      ],
    };
    const newFinalLecture = makeSampleLecture({
      deck_id: "deck:custom:recovered_socratic",
      frames: [newFrame1, base.frames[2]],
      total_frames: 2,
      custom_meta: {
        ...base.custom_meta,
        pace_mode: "socratic",
      },
    });

    const retryStreamGate: { finish: (() => void) | null } = { finish: null };
    const streamMock = vi
      .fn()
      // Attempt 1 (initial standard stream): renders 2 partial frames, then fails mid-stream with 429
      .mockImplementationOnce(async (_payload, callbacks) => {
        callbacks?.onVerifiedFacts?.(base.custom_meta.verified_facts);
        callbacks?.onFrameReady?.({
          frame_index: 1,
          total_frames: 3,
          is_first_frame: true,
          frame: oldFrame1,
        });
        callbacks?.onFrameReady?.({
          frame_index: 2,
          total_frames: 3,
          is_first_frame: false,
          frame: oldFrame2,
        });
        throw new CustomLectureApiError("Rate limited (429)", {
          kind: "rate_limited_429",
          status: 429,
        });
      })
      // Attempt 2 (switch to socratic): fails immediately BEFORE emitting any fresh frame
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      // Attempt 3 (banner retry of socratic): emits fresh frame 1, pauses so we can inspect mid-stream state, then finishes
      .mockImplementationOnce(async (_payload, callbacks) => {
        callbacks?.onFrameReady?.({
          frame_index: 1,
          total_frames: 2,
          is_first_frame: true,
          frame: newFrame1,
        });
        await new Promise<void>((resolve) => {
          retryStreamGate.finish = resolve;
        });
        callbacks?.onFrameReady?.({
          frame_index: 2,
          total_frames: 2,
          is_first_frame: false,
          frame: base.frames[2],
        });
        callbacks?.onDone?.(newFinalLecture);
        return newFinalLecture;
      });

    render(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={null}
        useStreaming={true}
        streamLectureFn={streamMock}
        loadPageExcerpt={vi.fn().mockResolvedValue({ locator: 42, text: "原文" })}
      />,
    );

    // 1) Attempt 1 fails mid-stream -> both partial frames preserved
    await waitFor(() => {
      expect(screen.getByTestId("custom-lecture-guard-banner")).toBeInTheDocument();
    });
    expect(screen.getByTestId("custom-lecture-frame-tab-1")).toHaveTextContent("旧尝试第1幕");
    expect(screen.getByTestId("custom-lecture-frame-tab-2")).toHaveTextContent("旧尝试第2幕");

    // Step to partial frame 2
    fireEvent.click(screen.getByTestId("custom-lecture-frame-tab-2"));
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveAttribute(
      "data-frame-id",
      "old_cf2",
    );

    // 2) Pace switch to socratic fails before any frame arrives -> old partial frames preserved & pace reverted to standard
    fireEvent.click(screen.getByTestId("custom-lecture-pace-socratic"));
    await waitFor(() => {
      expect(streamMock).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("custom-lecture-guard-banner")).toHaveTextContent("网络请求失败");
    });
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveAttribute(
      "data-frame-id",
      "old_cf2",
    );
    expect(screen.getByTestId("custom-lecture-pace-standard")).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // 3) Click banner Retry -> Attempt 3 emits first fresh frame (new_cf1)
    // CRITICAL: Must REPLACE [old_cf1, old_cf2] cleanly instead of merging [new_cf1, old_cf2]!
    fireEvent.click(screen.getByTestId("custom-lecture-banner-retry-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("custom-lecture-canvas")).toHaveAttribute(
        "data-frame-id",
        "new_cf1",
      );
    });
    expect(screen.getByTestId("custom-lecture-frame-tab-1")).toHaveTextContent("新重试第1幕");
    expect(screen.queryByTestId("custom-lecture-frame-tab-2")).not.toBeInTheDocument();
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveTextContent(
      "新重试第一幕内容：干净替换旧流",
    );
    expect(screen.getByTestId("custom-lecture-canvas")).not.toHaveTextContent("旧流第二幕");

    // 4) Complete Attempt 3 -> committed lecture commits cleanly with socratic active
    retryStreamGate.finish?.();
    const lastTab = await screen.findByTestId("custom-lecture-frame-tab-2");
    expect(screen.queryByTestId("custom-lecture-closure-slot")).not.toBeInTheDocument();
    fireEvent.click(lastTab);
    expect(screen.getByTestId("custom-lecture-closure-slot")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("custom-lecture-frame-tab-1"));
    expect(screen.queryByTestId("custom-lecture-closure-slot")).not.toBeInTheDocument();
    expect(screen.getByTestId("custom-lecture-pace-socratic")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("avoids double-wrapping already delimited SymPy expressions and allows repeated Escape dismissal if onClose keeps modal open", async () => {
    const onClose = vi.fn();
    const lecture = makeSampleLecture({
      custom_meta: {
        ...makeSampleLecture().custom_meta,
        verified_facts: {
          ...makeSampleLecture().custom_meta.verified_facts,
          expressions: [
            "$a = 5\\,\\text{m/s}^2$",
            "G_\\parallel = 10\\,\\text{N}",
            "\\(x = 2\\)",
          ],
        },
      },
    });

    render(
      <CustomLectureHostModal
        open={true}
        onClose={onClose}
        request={baseRequest}
        initialLecture={lecture}
        useStreaming={false}
        compileLectureFn={vi.fn()}
      />,
    );

    // 1) Verification badge details do NOT double-wrap expressions that already have math delimiters
    fireEvent.click(screen.getByTestId("custom-lecture-verification-badge"));
    const details = screen.getByTestId("custom-lecture-verification-details");
    expect(details.textContent).toContain("$a = 5\\,\\text{m/s}^2$");
    expect(details.textContent).not.toContain("$$a = 5\\,\\text{m/s}^2$$");
    expect(details.textContent).toContain("$G_\\parallel = 10\\,\\text{N}$");
    expect(details.textContent).toContain("\\(x = 2\\)");
    expect(details.textContent).not.toContain("$\\(x = 2\\)$");

    // 2) Escape dismissal calls onClose; same-turn duplicate native close is deduplicated;
    //    if parent keeps open=true, subsequent Escape MUST still invoke onClose!
    const dialogEl = screen.getByTestId("custom-lecture-host-modal");
    fireEvent(dialogEl, new Event("cancel", { cancelable: true }));
    expect(onClose).toHaveBeenCalledTimes(1);
    // Same-tick native close right after cancel is deduplicated
    fireEvent(dialogEl, new Event("close"));
    expect(onClose).toHaveBeenCalledTimes(1);

    // Second Escape while modal remains open MUST NOT be blocked
    fireEvent(dialogEl, new Event("cancel", { cancelable: true }));
    expect(onClose).toHaveBeenCalledTimes(2);

    // After microtask flush, a standalone native close also invokes onClose
    await Promise.resolve();
    fireEvent(dialogEl, new Event("close"));
    expect(onClose).toHaveBeenCalledTimes(3);
  });

  it("renders SymPy matrix LaTeX, aligned blocks, and multi-line $$ display equations cleanly through REAL unmocked KaTeX InlineMathText", () => {
    inlineMathControl.useReal = true;
    const matrixLecture = makeSampleLecture({
      frames: [
        {
          ...makeSampleLecture().frames[0],
          blocks: [
            {
              id: "cf1_board",
              kind: "board_markdown",
              markdown:
                "### 矩阵与多行公式核验\n$$\na = \\frac{G_\\parallel - f}{m}\n$$\n**关键结论 $3*x^2 = 12$**",
              tone: "neutral",
            },
          ],
        },
      ],
      custom_meta: {
        ...makeSampleLecture().custom_meta,
        verified_facts: {
          ...makeSampleLecture().custom_meta.verified_facts,
          solver_domain: "linear_algebra",
          expressions: [
            "A = \\left[\\begin{matrix}4 & 1\\\\2 & 3\\end{matrix}\\right]",
            "\\begin{aligned}a &= 5\\\\b &= 2\\end{aligned}",
            "$a = 5\\,\\text{m/s}^2$",
          ],
          verification_summary: "SymPy 已精确验算矩阵：det(A) = 10，特征值 λ = 5, λ = 2。",
        },
      },
    });

    render(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={matrixLecture}
        useStreaming={false}
        compileLectureFn={vi.fn()}
      />,
    );

    // 1) Multi-line $$...$$ display block renders via real KaTeX with zero literal "$$" leakage
    const board = screen.getByTestId("custom-lecture-board-cf1_board");
    expect(board.querySelector(".katex")).not.toBeNull();
    expect(board.querySelector(".katex-error")).toBeNull();
    expect(board.textContent).not.toContain("$$");
    expect(board.querySelector("strong")).not.toBeNull();

    // 2) Verification badge popover renders matrix equation `A = \left[\begin{matrix}...\end{matrix}\right]`
    //    AND `\begin{aligned}` AND already-delimited `$a = 5$` via real KaTeX with ZERO errors!
    fireEvent.click(screen.getByTestId("custom-lecture-verification-badge"));
    const details = screen.getByTestId("custom-lecture-verification-details");
    const katexNodes = details.querySelectorAll(".katex");
    expect(katexNodes.length).toBeGreaterThanOrEqual(3);
    expect(details.querySelector(".katex-error")).toBeNull();
    // Verify the ENTIRE matrix equation (including `A = \left[` and `\right]`) was compiled as one KaTeX node
    const annotations = Array.from(details.querySelectorAll("annotation")).map(
      (el) => el.textContent ?? "",
    );
    expect(
      annotations.some(
        (tex) => tex.includes("A =") && tex.includes("\\begin{matrix}"),
      ),
    ).toBe(true);
    // Strip hidden MathML <annotation> copy sources and verify ZERO raw TeX leaked into visible DOM
    const visibleClone = details.cloneNode(true) as HTMLElement;
    visibleClone.querySelectorAll(".katex-mathml").forEach((n) => n.remove());
    expect(visibleClone.textContent).not.toContain("\\left[");
    expect(visibleClone.textContent).not.toContain("\\right]");
    expect(visibleClone.textContent).not.toContain("\\begin{matrix}");
    expect(visibleClone.textContent).not.toContain("\\begin{aligned}");
  });

  it("does not wipe preloaded initialLecture when opening from closed, restores ready state after close mid-regeneration, and handles single-letter & radical quick-check answers", async () => {
    const lecture = makeSampleLecture({
      frames: [
        {
          ...makeSampleLecture().frames[0],
          quick_check: {
            check_id: "qc_letter_a",
            kc_id: "custom:free_question:1",
            question_zh: "10 秒快检：加速度的常用物理符号是什么？",
            expected_answer_canonical: "a",
            accepted_variants: [],
            praise_zh: "符号答对！",
            gentle_nudge_zh: "再想想加速度符号。",
            anchor_frame_id: "cf1",
            anchor_block_id: "cf1_board",
          },
        },
        {
          ...makeSampleLecture().frames[1],
          quick_check: {
            check_id: "qc_radical",
            kc_id: "custom:free_question:2",
            question_zh: "10 秒快检：匀速下滑的动摩擦因数 μ 是多少？",
            expected_answer_canonical: "sqrt(3)/3",
            accepted_variants: ["sqrt(3)/3"],
            praise_zh: "根式完全正确！",
            gentle_nudge_zh: "提示 tan30°。",
            anchor_frame_id: "cf2",
            anchor_block_id: "cf2_board",
          },
        },
      ],
    });

    const streamMock = vi.fn(
      () =>
        new Promise<CustomLectureResponse | null>(() => {
          // Intentionally unresolved to simulate mid-regeneration modal close
        }),
    );

    // 1) Mount closed (typical host pattern), then open with preloaded initialLecture
    const { rerender } = render(
      <CustomLectureHostModal
        open={false}
        onClose={vi.fn()}
        request={null}
        initialLecture={null}
        useStreaming={true}
        streamLectureFn={streamMock}
      />,
    );

    rerender(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={lecture}
        useStreaming={true}
        streamLectureFn={streamMock}
      />,
    );

    // Preloaded initialLecture MUST render immediately without triggering a spurious stream fetch
    expect(streamMock).not.toHaveBeenCalled();
    expect(screen.getByTestId("custom-lecture-canvas")).toHaveAttribute("data-frame-id", "cf1");

    // 2) Single-letter answer "a" MUST NOT be stripped as unit "A" (ampere); radical "√3/3" MUST match "sqrt(3)/3"
    const qcInput1 = screen.getByLabelText("快检答案输入");
    fireEvent.change(qcInput1, { target: { value: "a" } });
    fireEvent.submit(qcInput1.closest("form")!);
    expect(screen.getByTestId("custom-lecture-quick-check")).toHaveTextContent("符号答对！");

    fireEvent.click(screen.getByTestId("custom-lecture-frame-tab-2"));
    const qcInput2 = screen.getByLabelText("快检答案输入");
    fireEvent.change(qcInput2, { target: { value: "√3/3" } });
    fireEvent.submit(qcInput2.closest("form")!);
    expect(screen.getByTestId("custom-lecture-quick-check")).toHaveTextContent("根式完全正确！");

    // 3) Start pace switch (regenerating), close modal before it resolves, then reopen
    fireEvent.click(screen.getByTestId("custom-lecture-pace-socratic"));
    await waitFor(() => {
      expect(streamMock).toHaveBeenCalledTimes(1);
    });
    expect(screen.getByTestId("custom-lecture-regenerate-btn")).toBeDisabled();

    rerender(
      <CustomLectureHostModal
        open={false}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={lecture}
        useStreaming={true}
        streamLectureFn={streamMock}
      />,
    );
    rerender(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={lecture}
        useStreaming={true}
        streamLectureFn={streamMock}
      />,
    );

    // Must NOT be permanently wedged in regenerating / wrong pace!
    expect(screen.getByTestId("custom-lecture-regenerate-btn")).not.toBeDisabled();
    expect(screen.getByTestId("custom-lecture-pace-standard")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(streamMock).toHaveBeenCalledTimes(1);
  });

  it("does not fire a stale-page fetch when WhiteboardPdfReferenceRail switches to a different material after manual stepping", async () => {
    const loadPageExcerpt = vi.fn(async (_matId: string, pageNum: number) => ({
      locator: pageNum,
      text: `Page ${pageNum} text`,
    }));

    const anchorA = makeSamplePdfAnchor();
    const anchorB: PdfAnchorSpec = {
      material_id: "mat_calc_002",
      page_number: 10,
      excerpt_text: "微积分新教材第 10 页原书引文。",
      quote_locator: "ch1.p10.para1",
      title: "高等数学上册",
      frame_page_map: { cf1: 10 },
    };

    const { rerender } = render(
      <WhiteboardPdfReferenceRail
        pdfAnchor={anchorA}
        activeFrameId="cf1"
        open={true}
        onToggleOpen={vi.fn()}
        language="zh"
        loadPageExcerpt={loadPageExcerpt}
      />,
    );

    // Manually step away on Material A: 42 -> 43
    fireEvent.click(screen.getByTestId("wb-pdf-rail-next-page"));
    await waitFor(() => {
      expect(loadPageExcerpt).toHaveBeenCalledWith("mat_phys_001", 43, expect.any(AbortSignal));
    });
    expect(screen.getByTestId("wb-pdf-rail-page-badge")).toHaveTextContent("第 43 页");

    // Switch to Material B (anchor page 10 with inline excerpt_text)
    rerender(
      <WhiteboardPdfReferenceRail
        pdfAnchor={anchorB}
        activeFrameId="cf1"
        open={true}
        onToggleOpen={vi.fn()}
        language="zh"
        loadPageExcerpt={loadPageExcerpt}
      />,
    );

    expect(screen.getByTestId("wb-pdf-rail-page-badge")).toHaveTextContent("第 10 页");
    // CRITICAL: Must NEVER fetch mat_calc_002 page 43!
    expect(loadPageExcerpt).toHaveBeenCalledTimes(1);
    expect(loadPageExcerpt).not.toHaveBeenCalledWith("mat_calc_002", 43, expect.anything());
  });

  it("renders GFM markdown tables and KaTeX in frame tabs, passes paceMode to subtitle slot, and supports hidden duplicate pace bar", () => {
    inlineMathControl.useReal = true;
    const base = makeSampleLecture();
    const tableLecture = makeSampleLecture({
      frames: [
        {
          ...base.frames[0],
          keypoint_zh: "用定义求 $f'(x)$ 符号表",
          blocks: [
            {
              id: "cf1_tbl",
              kind: "board_markdown",
              markdown:
                "| 区间 | $f'(x)$ | 单调性 |\n|:---:|:---:|:---:|\n| $(-\\infty, -1)$ | $+$ | 递增 |\n| $(-1, 1)$ | $-$ | 递减 |",
              tone: "neutral",
            },
          ],
        },
        base.frames[1],
      ],
    });
    const seenPaceModes: string[] = [];
    render(
      <CustomLectureHostModal
        open={true}
        onClose={vi.fn()}
        request={baseRequest}
        initialLecture={tableLecture}
        language="zh"
        renderSubtitleBar={({ frameIndex, totalFrames, paceMode }) => {
          seenPaceModes.push(`${frameIndex}/${totalFrames}:${paceMode}`);
          return <div data-testid="slot-pace-sync">{`${frameIndex}/${totalFrames}:${paceMode}`}</div>;
        }}
      />,
    );

    const board = screen.getByTestId("custom-lecture-board-cf1_tbl");
    expect(board.querySelector("table")).not.toBeNull();
    expect(board.querySelectorAll("thead th").length).toBe(3);
    expect(board.querySelectorAll("tbody tr").length).toBe(2);
    expect(board.textContent).not.toContain(":---:");

    const tab1 = screen.getByTestId("custom-lecture-frame-tab-1");
    expect(tab1.querySelector(".katex")).not.toBeNull();
    expect(tab1.textContent).not.toContain("$f'(x)$");

    expect(screen.getByTestId("slot-pace-sync")).toHaveTextContent("1/2:standard");
    expect(seenPaceModes[seenPaceModes.length - 1]).toBe("1/2:standard");
  });
});
