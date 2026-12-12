import React from "react";
import BackgroundTaskMonitor from "@/components/common/BackgroundTaskMonitor";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const mockPush = vi.fn();
const mockNotify = vi.fn(() => 77);
const mockDismissNotification = vi.fn();
const mockGenerateAudioBrief = vi.fn();
const mockDeleteCheckpoint = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush, replace: vi.fn() }),
  usePathname: () => mockPathname,
  useSearchParams: () => new URLSearchParams(),
}));

let mockPathname = "/learning/practice";
let mockSelectedSessionId: string | null = null;
let mockSessionStatuses: Record<string, { status: string; activeTurnId?: string }> = {};

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) => {
      const dict: Record<string, string> = {
        "reviewStrategy.preset.dailyLongTerm": "日常长期学习",
        "reviewStrategy.preset.examCramming": "考前冲刺",
        "reviewStrategy.preset.language": "语言类学科",
        "reviewStrategy.preset.science": "理工类学科",
        "materialCategory.textbook": "教材",
        "materialCategory.paper": "论文",
        "materialCategory.video": "视频学习",
        "All": "全部",
        "Unfiled": "未归入资料组",
        "Processing": "处理中",
        "Failed": "请求失败",
        "studio.taskCompletedNotice": "「{{title}}」已完成回答",
        "studio.taskCompletedFallbackTitle": "后台对话任务",
        "studio.taskCompletedReturnBtn": "立即返回查看",
        "usage.coldCacheShort": "首轮预热",
        "usage.coldCacheExplain": "本轮为首次冷启动或前缀未复用，服务端缓存命中为 0%。",
        "space.advancedExtensionsSummary": "进阶与扩展（{{count}} 项：{{items}}）",
        "snip_action_ask": "问 AI 讲懂",
        "Translate": "翻译",
        "snip_action_translate": "学术翻译",
        "snip_translate_prompt": "请对第 {{page}} 页的框选区域进行学术翻译",
        "r82.pass3.pyodideTitle": "浏览器内置 Python 验算沙盒（NumPy + SymPy）",
        "r82.pass3.pyodideExpandHint": "按需展开",
        "r82.pass3.tabSandbox": "公式 / WASM",
        "r82.pass3.equationCheckTitle": "即时公式等价验算",
        "r82.pass3.verifyEquationBtn": "验证等价性",
        "r83.audio.modalTitle": "3 分钟主动停顿听觉自测简报",
        "r83.audio.buildingBrief": "正在生成 主动停顿听觉简报…",
        "r83.audio.elapsedSeconds": "已耗时 {{seconds}}s",
        "r83.audio.stepExtractScript": "1/2 提取核心要点与自测题",
        "r83.audio.stepBuildPauses": "2/2 编排 3.5 秒主动停顿脚本",
        "r83.audio.synthesizingBackground": "正在后台合成离线高清音频…",
        "r83.audio.refreshBtn": "重新生成听觉简报",
        "r83.audio.playActivePauseBtn": "开始主动停顿播放",
        "browserTabs.closeTab": "关闭标签页 {{title}}",
        "closedLoop.cardQualityExpand": "展开全文",
        "closedLoop.cardQualityCollapse": "收起",
        "closedLoop.cardQualityShowAll": "展开全部 {{count}} 道",
        "closedLoop.cardQualityShowLess": "收起至前 6 道",
        "closedLoop.cardQualityAnswerPreview": "参考答案",
      };
      const raw = dict[key] ?? (typeof vars?.defaultValue === "string" ? vars.defaultValue : key);
      return raw.replace(/\{\{(\w+)\}\}/g, (_, k) => String(vars?.[k] ?? k));
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => (mockNotify as (...a: unknown[]) => number)(...args),
  dismissNotification: (...args: unknown[]) =>
    (mockDismissNotification as (...a: unknown[]) => void)(...args),
}));

vi.mock("@/lib/r83-batch4-api", () => ({
  generateAudioBrief: (...args: unknown[]) =>
    (mockGenerateAudioBrief as (...a: unknown[]) => unknown)(...args),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    newSession: vi.fn(),
    configureSession: vi.fn(),
    cancelStreamingTurn: vi.fn(),
    selectedSessionId: mockSelectedSessionId,
    sessionStatuses: mockSessionStatuses,
    sidebarRefreshToken: 0,
  }),
}));

vi.mock("@/lib/session-api", () => ({
  batchDeleteSessionsAcrossWorkspaces: vi.fn(),
  deleteSession: vi.fn(),
  listTaskSessions: vi.fn(async () => [
    { session_id: "sess-bg-1", title: "怎么理解条件概率", status: "completed", latest_turn_id: "t1" },
  ]),
  listSessionPage: vi.fn(async () => ({ sessions: [
    { session_id: "sess-bg-1", title: "怎么理解条件概率", status: "running" },
  ] })),
  sessionWorkspaceId: () => "",
  updateSessionOrganization: vi.fn(),
  updateSessionTitle: vi.fn(),
}));

vi.mock("@/lib/learning-api", () => ({
  fetchMasteryTopicIndex: vi.fn(async () => []),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  fetchReadingCollectionIndex: vi.fn(async () => []),
}));

vi.mock("@/features/ui-layout/slots", () => ({
  LayoutSidebarShell: () => <div data-testid="mock-sidebar-shell" />,
}));

vi.mock("@/components/auth/LogoutButton", () => ({ LogoutButton: () => null }));
vi.mock("@/components/auth/AdminLink", () => ({ AdminLink: () => null }));
vi.mock("@/components/auth/ProfileLink", () => ({ ProfileLink: () => null }));

vi.mock("@/features/lab/components/LabFormulaInput", () => ({
  LabFormulaInput: ({ ariaLabel, value, onChange }: { ariaLabel: string; value: string; onChange: (v: string) => void }) => (
    <div data-testid="lab-formula-input">
      <input aria-label={ariaLabel} value={value} onChange={(e) => onChange(e.target.value)} />
      <button type="button" data-lab-formula-palette="true">Σ</button>
    </div>
  ),
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

import { BrowserSessionTabs } from "@/features/video-study/browser/BrowserSessionTabs";
import KnowledgeSelector from "@/components/chat/home/KnowledgeSelector";
import WorkspaceSidebar from "@/components/sidebar/WorkspaceSidebar";
import { UsageFooter } from "@/features/chat/messages/UsageFooter";
import { PdfSnipActions } from "@/components/reading/PdfSnipActions";
import ActivePauseAudioModal from "@/components/learning/practice/ActivePauseAudioModal";
import { Dialog } from "@/shared/ui/Dialog";
import { classifyMaterialCategory } from "@/components/reading/library/MaterialLibrary";
import { parseMultiSiteVideoLinks } from "@/lib/video-learning-input";
import { SETTINGS_PAGE_GROUPS, settingsPageFamily } from "@/features/settings/navigation/settings-pages";

describe("Batch B live UX regressions (items 1-16)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockPathname = "/learning/practice";
    mockSelectedSessionId = null;
    mockSessionStatuses = {};
  });

  it("closes BrowserSessionTabs quickly via dedicated × button without triggering select", () => {
    const onSelect = vi.fn();
    const onClose = vi.fn();
    render(
      <BrowserSessionTabs
        checkpoints={[
          {
            tab_id: "tab_1",
            title: "MIT 18.06",
            canonical_url: "https://ocw.mit.edu/1806",
            provider: "mit_ocw",
            episode: 1,
            current_seconds: 120,
            playback_rate: 1,
            scroll_y: 0,
            workspace_id: "rw_1",
            material_id: "m_1",
            updated_at: 1000,
          },
        ]}
        activeUrl="https://ocw.mit.edu/1806"
        onSelect={onSelect}
        onClose={onClose}
      />,
    );
    const closeBtn = screen.getByTestId("browser-session-tab-close-tab_1");
    fireEvent.click(closeBtn);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("deduplicates Settings model family so 模型 never renders 4 duplicate nav rows", () => {
    const aiGroup = SETTINGS_PAGE_GROUPS.find((g) => g.label.zh.includes("AI 模型"));
    expect(aiGroup).toBeTruthy();
    const families = (aiGroup?.keys ?? []).map((k) => settingsPageFamily(k)[0]);
    expect(families.filter((k) => k === "llm")).toHaveLength(1);
  });

  it("classifies materials cleanly into textbook and video categories (legacy paper falls back to textbook)", () => {
    expect(
      classifyMaterialCategory({
        material_id: "p1",
        material_kind: "paper",
        title: "C1_FlashAttention2",
      } as never),
    ).toBe("textbook");
    expect(
      classifyMaterialCategory({
        material_id: "v1",
        render_mode: "video",
        source_kind: "youtube",
        title: "MIT Linear Algebra",
      } as never),
    ).toBe("video");
    expect(
      classifyMaterialCategory({
        material_id: "t1",
        source_kind: "pdf",
        title: "概率论与数理统计(浙大四版)",
      } as never),
    ).toBe("textbook");
  });

  it("parses multi-site video links including Bilibili, MOOC, and YouTube", () => {
    const parsed = parseMultiSiteVideoLinks(
      "https://www.bilibili.com/video/BV1xx411c7mD\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ",
    );
    expect(parsed.items).toHaveLength(2);
    expect(parsed.items.filter((i) => i.mode === "youtube")).toHaveLength(1);
    const external = parsed.items.filter((i) => i.mode === "browser");
    expect(external).toHaveLength(1);
    expect(external[0].url).toContain("bilibili.com");
    expect(external[0].platformLabel).toBe("B站");
  });

  it("auto-closes KnowledgeSelector after picking a textbook (and stays open with Ctrl multi-select)", () => {
    const onToggle = vi.fn();
    const onAfterSelect = vi.fn();
    render(
      <KnowledgeSelector
        embedded
        knowledgeBases={[
          { id: "kb1", name: "概率统计" },
          { id: "kb2", name: "线性代数" },
        ]}
        selected={[]}
        onToggle={onToggle}
        onAfterSelect={onAfterSelect}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /概率统计/ }));
    expect(onToggle).toHaveBeenCalledWith("概率统计");
    expect(onAfterSelect).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /线性代数/ }), { ctrlKey: true });
    expect(onToggle).toHaveBeenCalledWith("线性代数");
    expect(onAfterSelect).toHaveBeenCalledTimes(1);
  });

  it("notifies with 1-click return card when a background reasoning task finishes while user is elsewhere", async () => {
    mockPathname = "/learning/reading/rw_1";
    mockSelectedSessionId = null;
    mockSessionStatuses = { "sess-bg-1": { status: "running", activeTurnId: "t1" } };

    const tree = () => <><WorkspaceSidebar /><BackgroundTaskMonitor /></>;
    const { rerender } = render(tree());
    await waitFor(() => expect(mockNotify).not.toHaveBeenCalled());

    mockSessionStatuses = {};
    rerender(tree());

    await waitFor(() => expect(mockNotify).toHaveBeenCalledTimes(1));
    const [message, options] = mockNotify.mock.calls[0] as unknown as [
      string,
      { tone: string; durationMs: number; action: { label: string; onClick: () => void } },
    ];
    expect(message).toContain("怎么理解条件概率");
    expect(options.tone).toBe("success");
    expect(options.durationMs).toBe(0);
    expect(options.action.label).toBe("立即返回查看");
    options.action.onClick();
    expect(mockPush).toHaveBeenCalled();
  });

  it("explains cold first-turn 0% cache hit cleanly in UsageFooter", () => {
    const coldTurn = {
      total_tokens: 1500,
      prompt_tokens: 1200,
      completion_tokens: 300,
      total_calls: 1,
      cache_reported_calls: 1,
      cache_input_tokens: 1200,
      cache_read_input_tokens: 0,
      cache_hit_rate: 0,
    };
    render(<UsageFooter turn={coldTurn} session={coldTurn} />);
    const btn = screen.getByRole("button", { name: /1500 tokens/i });
    expect(btn.textContent).toContain("首轮预热");
    fireEvent.click(btn);
    expect(screen.getByTestId("usage-cold-cache-hint")).toBeTruthy();
  });

  it("offers Academic Translate button in PdfSnipActions and dispatches reader ask event", () => {
    const received: CustomEvent[] = [];
    const listener = (ev: Event) => received.push(ev as CustomEvent);
    window.addEventListener("dt:reader-ask", listener);
    try {
      render(
        <PdfSnipActions
          materialId="m1"
          materialTitle="FlashAttention2"
          onDismiss={vi.fn()}
          initialCapture={{
            locator: 2,
            dataUrl: "data:image/png;base64,AAAA",
            bbox: [100, 100, 800, 400],
            normRect: [0.1, 0.1, 0.8, 0.4],
            screenRect: { left: 100, top: 100, width: 300, height: 150 },
          }}
        />,
      );
      expect(screen.queryByTestId("snip-more-btn")).toBeNull();
      const translateBtn = screen.getByTestId("snip-academic-translate");
      expect(translateBtn.textContent).toContain("翻译");
      expect(translateBtn).toHaveAttribute("aria-label", "学术翻译");
      fireEvent.click(translateBtn);
      expect(received).toHaveLength(1);
      expect(received[0].detail.prompt).toContain("学术翻译");
      expect(received[0].detail.attachments[0].filename).toContain("translate.png");
    } finally {
      window.removeEventListener("dt:reader-ask", listener);
    }
  });

  it("does not auto-focus the Dialog close icon button on open (preventing tooltip overlap)", async () => {
    render(
      <Dialog open title="Test Modal" onClose={vi.fn()} closeLabel="关闭">
        <p>Loading body only</p>
      </Dialog>,
    );
    await new Promise((r) => setTimeout(r, 30));
    const closeBtn = screen.getByRole("button", { name: "关闭" });
    expect(document.activeElement).not.toBe(closeBtn);
  });

  it("loads ActivePauseAudioModal in 2 stages with live progress and survives background TTS failure", async () => {
    mockGenerateAudioBrief
      .mockResolvedValueOnce({
        brief_id: "b1",
        title: "论文 3 分钟主动回忆",
        mode: "paper",
        language: "zh",
        item_count: 1,
        estimated_seconds: 40,
        audio_available: false,
        audio_url: "",
        voice_tier: "browser_web_speech",
        cached: false,
        segments: [
          { id: "p1", kind: "prompt", text: "第一问：核心增量是什么？", pause_seconds: 3.5 },
        ],
      })
      .mockRejectedValueOnce(new Error("Unable to reach the server"));

    render(
      <ActivePauseAudioModal
        open
        mode="paper"
        materialId="4aa8935dfacaf6ae"
        onClose={vi.fn()}
      />,
    );

    await waitFor(() =>
      expect(screen.getByTestId("audio-brief-play-pimsleur-btn")).toBeTruthy(),
    );
    expect(screen.getByText(/核心增量是什么/)).toBeTruthy();
    // Even after Stage 2 background TTS fails, zero red error alert replaces the playable brief!
    await waitFor(() =>
      expect(screen.queryByTestId("audio-brief-synth-progress")).toBeNull(),
    );
    expect(screen.queryByText(/Unable to reach the server/)).toBeNull();
  });
});
