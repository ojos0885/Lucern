import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import LearningBrowserPage from "@/components/reading/library/LearningBrowser";
import { BrowserStudySidecar } from "@/components/reading/library/BrowserStudySidecar";
import { parseLectureSourceAnchor } from "@/lib/learning-browser";
import { QUICK_PRESETS } from "@/components/chat/home/onboarding/provider-presets";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  command: vi.fn(),
  apiFetch: vi.fn(),
  batchDecide: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  openVideoStudy: vi.fn(),
  videoStudyLookup: async () => ({ saved: false }),
}));

vi.mock("@/hooks/useVideoLearningText", () => ({
  useVideoLearningText: () => (key: string) => key,
}));

vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => path,
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
}));

vi.mock("@/lib/closed-loop-api", () => ({
  batchDecideStagedCards: mocks.batchDecide,
  convertAnnotationToCard: vi.fn(async () => ({ ok: true })),
}));

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  delete window.learningBrowser;
  vi.unstubAllGlobals();
});

describe("R77 Phase 4 Multi-Platform Lecture Workbench", () => {
  it("renders MOOC & Cloud Drive presets on launchpad and opens official HTTPS URLs", async () => {
    mocks.command.mockImplementation(async (action: string, payload?: { url?: string }) => {
      if (action === "open" && payload?.url) {
        return {
          ok: true,
          state: {
            url: payload.url,
            title: "中国大学 MOOC",
            loading: false,
            canGoBack: false,
            canGoForward: false,
            error: "",
            network: "direct",
            video: null,
          },
        };
      }
      return {
        ok: true,
        state: {
          url: "",
          title: "",
          loading: false,
          canGoBack: false,
          canGoForward: false,
          error: "",
          network: "direct",
          video: null,
        },
      };
    });

    window.learningBrowser = { command: mocks.command, onState: () => () => {} };
    render(<LearningBrowserPage />);

    const moocBtn = await screen.findByTestId("launchpad-platform-mooc");
    expect(moocBtn).toBeVisible();
    expect(screen.getByTestId("launchpad-platform-baidu-pan")).toBeVisible();
    expect(screen.getByTestId("launchpad-platform-quark-pan")).toBeVisible();

    fireEvent.click(moocBtn);
    await waitFor(() =>
      expect(mocks.command).toHaveBeenCalledWith("open", {
        url: "https://www.icourse163.org/",
      }),
    );
  });

  it("supports Digest chapters/concept map, clickable seek, batch FSRS cards, and RAG library save", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.endsWith("/api/reading/browser-sidecar/open")) {
        return new Response(
          JSON.stringify({
            workspace_id: "rw_lec_mooc_abc",
            material_id: "lec_mooc_abc_p1",
            provider: "mooc",
            bvid: "",
            episode: 1,
            title: "高等数学：微积分核心",
            canonical_url: "https://www.icourse163.org/learn/TEST",
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/reading/browser-sidecar/digest")) {
        return new Response(
          JSON.stringify({
            title: "高等数学：微积分核心",
            provider: "mooc",
            segment_count: 2,
            duration_seconds: 260,
            duration_clock: "04:20",
            executive_summary: "系统讲解拉格朗日中值定理与定积分几何意义。",
            key_takeaways: ["[00:15] 拉格朗日中值定理", "[03:40] 牛顿-莱布尼茨公式"],
            chapters: [
              {
                index: 1,
                start_seconds: 15,
                end_seconds: 180,
                clock: "00:15",
                end_clock: "03:00",
                title: "章节 1：拉格朗日中值定理",
                summary: "闭区间连续、开区间可导必存在切线平行于割线。",
                key_points: ["闭区间连续"],
                keywords: ["拉格朗日", "中值定理"],
              },
              {
                index: 2,
                start_seconds: 220,
                end_seconds: 260,
                clock: "03:40",
                end_clock: "04:20",
                title: "章节 2：牛顿-莱布尼茨公式",
                summary: "连接不定积分与定积分。",
                key_points: ["微积分基本定理"],
                keywords: ["牛顿-莱布尼茨"],
              },
            ],
            concept_map: {
              title: "高等数学：微积分核心",
              nodes: [
                { id: "root", label: "高等数学", kind: "root", timestamp_seconds: 0, clock: "00:00" },
                {
                  id: "ch_1",
                  label: "拉格朗日中值定理",
                  kind: "chapter",
                  timestamp_seconds: 15,
                  clock: "00:15",
                },
              ],
              edges: [{ source: "root", target: "ch_1" }],
              mermaid: 'flowchart LR\n    root["高等数学"] --> ch_1["拉格朗日中值定理"]',
            },
            segments: [],
            llm_enhanced: false,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/reading/browser-sidecar/generate-cards")) {
        return new Response(
          JSON.stringify({
            created_count: 0,
            cards: [
              { draft_id: "draft-1", clock: "00:15", section_title: "中值定理", question: "何时有中值？", correct_answer: "闭区间连续且开区间可导。" },
              { draft_id: "draft-2", clock: "03:40", section_title: "积分定理", question: "如何计算定积分？", correct_answer: "原函数在两端的差。" },
            ],
            practice_href: "/learning/practice",
            llm_enhanced: false,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/reading/browser-sidecar/save-to-library")) {
        return new Response(
          JSON.stringify({
            ok: true,
            material_id: "mat_lec_1",
            workspace_id: "rw_lec_mooc_abc",
            title: "[网课讲义] 高等数学：微积分核心",
            char_count: 680,
            chapter_count: 2,
            segment_count: 2,
            read_href: "/learning/reading/rw_lec_mooc_abc?material=mat_lec_1&unit=1",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const onCommand = vi.fn(async () => ({ ok: true }));
    render(
      <BrowserStudySidecar
        video={{
          url: "https://www.icourse163.org/learn/TEST",
          seconds: 0,
          provider: "mooc",
          episode: 1,
        }}
        title="高等数学：微积分核心"
        onCommand={onCommand}
        onCollapseImmersive={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("sidecar-tab-digest"));
    fireEvent.click(screen.getByTestId("sidecar-toggle-import-btn"));
    fireEvent.change(screen.getByTestId("sidecar-transcript-textarea"), {
      target: { value: "[00:15] 拉格朗日中值定理\n[03:40] 牛顿-莱布尼茨公式" },
    });

    fireEvent.click(screen.getByTestId("sidecar-build-digest-btn"));
    expect(await screen.findByText("章节 1：拉格朗日中值定理")).toBeVisible();
    expect(screen.getByText("系统讲解拉格朗日中值定理与定积分几何意义。")).toBeVisible();

    // Clicking chapter timestamp seeks the left player (V2-P0 verified seek)
    fireEvent.click(screen.getByRole("button", { name: "03:40" }));
    expect(onCommand).toHaveBeenCalledWith("seek", { seconds: 220, verify: true, maxWaitMs: 10000 });

    // Batch generate FSRS cards + Save to Library (RAG)
    mocks.batchDecide.mockResolvedValueOnce({ count: 2 });
    fireEvent.click(screen.getByTestId("sidecar-batch-fsrs-btn"));
    fireEvent.click(await screen.findByText("00:15 · 中值定理"));
    expect(await screen.findByText("何时有中值？")).toBeVisible();
    expect(await screen.findByText("闭区间连续且开区间可导。")).toBeVisible();
    expect(mocks.batchDecide).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Add 2 previewed cards|将预览的 2 张/ }));
    expect(mocks.batchDecide).toHaveBeenCalledWith(["draft-1", "draft-2"], "accept");
    expect(await screen.findByText(/Review 2 cards in Practice|前往刷题复习 2 张新卡/)).toBeVisible();

    fireEvent.click(screen.getByTestId("sidecar-save-library-btn"));
    expect(await screen.findByText(/Open in Reading Library|在阅读资料库打开讲义/)).toBeVisible();
  });

  it("supports 1-click blackboard frame OCR -> FSRS card and graceful Live ASR stop", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.endsWith("/api/reading/browser-sidecar/open")) {
        return new Response(
          JSON.stringify({
            workspace_id: "rw_lec_baidu_1",
            material_id: "lec_baidu_1_p1",
            provider: "baidu_pan",
            bvid: "",
            episode: 1,
            title: "考研数学强化班",
            canonical_url: "https://pan.baidu.com/s/demo",
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/reading/browser-sidecar/blackboard-to-card")) {
        return new Response(
          JSON.stringify({
            ok: true,
            saved: true,
            vision_used: true,
            vision_required: false,
            timestamp_seconds: 125,
            clock: "02:05",
            extracted_ocr: "$\\int_a^b f(x)dx = F(b)-F(a)$",
            card: {
              question_id: "lec_bb_1",
              timestamp_seconds: 125,
              clock: "02:05",
              section_title: "[02:05] 黑板截图",
              question: "回忆微积分基本定理",
              correct_answer: "$\\int_a^b f(x)dx = F(b)-F(a)$",
              explanation: "公式推导",
            },
            message: "已提取 [02:05] 板书并加入 FSRS 复习池。",
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/reading/browser-sidecar/transcribe-chunk")) {
        return new Response(
          JSON.stringify({
            ok: false,
            engine: "unconfigured",
            text: "",
            segments: [],
            message: "尚未配置语音转写模型（STT）。",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const onCommand = vi.fn(async (action: string) => {
      if (action === "capture-board-frame" || action === "capture-view-frame") {
        return {
          ok: true,
          frame: {
            base64: "AAAA",
            mimeType: "image/jpeg",
            dataUrl: "data:image/jpeg;base64,AAAA",
            seconds: 125,
          },
        };
      }
      if (action === "capture-audio-chunk") {
        return {
          ok: true,
          audio: {
            base64: "T2dnUw==",
            mimeType: "audio/webm",
            startSeconds: 125,
            endSeconds: 133,
          },
        };
      }
      return { ok: true };
    });

    render(
      <BrowserStudySidecar
        video={{
          url: "https://pan.baidu.com/s/demo",
          seconds: 125,
          provider: "baidu_pan",
          episode: 1,
        }}
        title="考研数学强化班"
        onCommand={onCommand}
        onCollapseImmersive={vi.fn()}
      />,
    );

    // 1. Capture board -> click 1-click OCR -> FSRS
    fireEvent.click(screen.getByTestId("sidecar-capture-board-btn"));
    const ocrBtn = await screen.findByTestId("sidecar-blackboard-to-card-btn");
    fireEvent.click(ocrBtn);
    expect(await screen.findByTestId("sidecar-status-banner")).toHaveTextContent("已提取 [02:05] 板书并加入 FSRS 复习池。");

    // 2. Toggle Live ASR -> gracefully reports unconfigured STT without crashing
    fireEvent.click(screen.getByTestId("sidecar-live-asr-btn"));
    await waitFor(() =>
      expect(screen.getByTestId("sidecar-status-banner")).toHaveTextContent("尚未配置语音转写模型（STT）"),
    );
  });

  it("R78: parses lecture jump-back anchors, binds SiliconFlow 4-in-1 STT, and hydrates persisted sidecar state + inline Mermaid", async () => {
    const anchor = parseLectureSourceAnchor(
      "公式推导要点\n\nSource: https://www.icourse163.org/learn/TEST @ 03:40",
    );
    expect(anchor).not.toBeNull();
    expect(anchor?.seconds).toBe(220);
    expect(anchor?.clock).toBe("03:40");
    expect(anchor?.href).toContain("/learning/reading/materials?view=video&tab=browser");
    expect(anchor?.href).toContain("t=220");
    expect(anchor?.href).toContain("sidecar=1");

    const sfPreset = QUICK_PRESETS.find((p) => p.id === "siliconflow");
    expect(sfPreset?.sttModel?.model).toBe("FunAudioLLM/SenseVoiceSmall");

    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.endsWith("/api/reading/browser-sidecar/open")) {
        return new Response(
          JSON.stringify({
            workspace_id: "rw_lec_mooc_persist",
            material_id: "lec_mooc_persist_p1",
            provider: "mooc",
            bvid: "",
            episode: 1,
            title: "概率论",
            canonical_url: "https://www.icourse163.org/learn/PROB",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/reading/browser-sidecar/state")) {
        return new Response(
          JSON.stringify({
            found: true,
            updated_at: 1760000000,
            notes: [{ id: "n_saved", seconds: 65, text: "已持久化笔记：贝叶斯基率谬误" }],
            subtitles: [],
            messages: [],
            digest: {
              title: "概率论",
              provider: "mooc",
              segment_count: 1,
              duration_seconds: 120,
              duration_clock: "02:00",
              executive_summary: "恢复的摘要",
              key_takeaways: [],
              chapters: [],
              concept_map: {
                title: "概率论",
                nodes: [
                  { id: "root", label: "概率论", kind: "root", timestamp_seconds: 0, clock: "00:00" },
                  { id: "c1", label: "贝叶斯", kind: "chapter", timestamp_seconds: 65, clock: "01:05" },
                ],
                edges: [{ source: "root", target: "c1" }],
                mermaid: 'flowchart LR\n    root["概率论"] --> c1["贝叶斯"]',
              },
              segments: [],
              llm_enhanced: false,
            },
            raw_transcript: "",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });

    render(
      <BrowserStudySidecar
        video={{
          url: "https://www.icourse163.org/learn/PROB",
          seconds: 0,
          provider: "mooc",
          episode: 1,
        }}
        title="概率论"
        onCommand={vi.fn(async () => ({ ok: true }))}
        onCollapseImmersive={vi.fn()}
      />,
    );

    // Persisted digest + inline Mermaid container hydrate automatically
    fireEvent.click(screen.getByTestId("sidecar-tab-digest"));
    expect(await screen.findByText("恢复的摘要")).toBeVisible();
    expect(screen.getByTestId("sidecar-concept-map-mermaid")).toBeVisible();

    // Persisted note hydrates automatically
    fireEvent.click(screen.getByTestId("sidecar-tab-notes"));
    expect(await screen.findByText("已持久化笔记：贝叶斯基率谬误")).toBeVisible();
  });
});
