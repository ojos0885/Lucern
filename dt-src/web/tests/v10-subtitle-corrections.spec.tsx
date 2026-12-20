import React from "react";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import correctionSample from "@/contracts/examples/subtitle-correction.json";
import { MediaReadingStage } from "@/components/reading/workspace/MediaReadingStage";
import { useReadingWorkspace } from "@/components/reading/workspace/useReadingWorkspace";
import {
  ReadingWorkspaceApiError,
  SubtitleCorrectionConflictError,
  type ReadingLibraryMaterial,
  type SubtitleCueDetail,
} from "@/lib/reading-workspace-api";
import { clearTranscriptCache, getCachedTranscript, setCachedTranscript } from "@/lib/transcript-cache";
import { recoveryPrincipal, updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import type { TranscriptRow } from "@/components/reading/workspace/types";

const mocks = vi.hoisted(() => ({
  seeks: [] as number[],
  plays: 0,
  pauses: 0,
  currentTime: 120,
  onTime: null as null | ((s: number, d: number) => void),
  seenRevisions: [] as number[],
  getPosition: vi.fn(),
  savePosition: vi.fn(),
  getReadingTranscriptPage: vi.fn(),
  listBookmarks: vi.fn(),
  getWorkspace: vi.fn(),
  listConversations: vi.fn(),
  getSubtitleCueDetail: vi.fn(),
  patchSubtitleCueText: vi.fn(),
  getVideoStudyResult: vi.fn(),
  getCoWriterDocument: vi.fn(),
  updateMaterialRevision: vi.fn(),
  openMaterial: vi.fn(),
  material: null as {
    material_id: string;
    unit: string;
    unit_count: number;
    revision: number;
    unit_refs: Array<{ locator: number; title: string; source_href: string }>;
  } | null,
  chatState: {
    sessionId: "sess-v10" as string | null,
    messages: [
      {
        id: 1,
        parentMessageId: null,
        role: "user",
        content: "提取要点",
        requestSnapshot: {
          readingMaterialId: "example-material",
          readingMaterialRevision: 4,
          config: { video_study_task: "points" },
        },
      },
      {
        id: 2,
        parentMessageId: 1,
        role: "assistant",
        content: "旧版要点",
        trace: { turn_id: "turn-old" },
        events: [],
      },
    ] as Array<Record<string, unknown>>,
    selectedBranches: {},
    isStreaming: false,
    language: "zh",
  },
  configureSession: vi.fn(),
  loadSession: vi.fn(),
  newSession: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    prefetch: _prefetch,
    ...rest
  }: {
    children: React.ReactNode;
    href: string;
    prefetch?: boolean;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

const stableTranslate = (key: string) => key;

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: stableTranslate,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/reading-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    getReadingPosition: mocks.getPosition,
    saveReadingPosition: mocks.savePosition,
    getReadingTranscriptPage: mocks.getReadingTranscriptPage,
    listBookmarks: mocks.listBookmarks,
    rawMaterialUrl: (id: string) => `/materials/${id}/raw`,
  };
});

vi.mock("@/lib/reading-workspace-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-workspace-api")>();
  return {
    ...actual,
    getReadingWorkspace: mocks.getWorkspace,
    listReadingConversations: mocks.listConversations,
    getSubtitleCueDetail: mocks.getSubtitleCueDetail,
    patchSubtitleCueText: mocks.patchSubtitleCueText,
    getVideoStudyResult: mocks.getVideoStudyResult,
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: mocks.chatState,
    sendMessage: vi.fn(),
    cancelStreamingTurn: vi.fn(),
    configureSession: mocks.configureSession,
    loadSession: mocks.loadSession,
    newSession: mocks.newSession,
  }),
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material: mocks.material,
    annotations: [],
    openMaterial: mocks.openMaterial,
    closeMaterial: vi.fn(),
    saveMark: vi.fn().mockResolvedValue(true),
    removeMark: vi.fn().mockResolvedValue(undefined),
    mergeMark: vi.fn(),
    updateMaterialRevision: mocks.updateMaterialRevision,
    reportViewport: vi.fn(),
  }),
}));

vi.mock("@/components/reading/workspace/VideoCourseTools", () => ({
  VideoCourseTools: ({ revision }: { revision: number }) => {
    mocks.seenRevisions.push(revision);
    return <div data-testid="course-tools-rev" data-rev={revision} />;
  },
}));

vi.mock("@/components/reading/workspace/VideoLearningTools", () => ({
  VideoLearningTools: ({
    revision,
    transcript,
  }: {
    revision: number;
    transcript: TranscriptRow[];
  }) => (
    <div
      data-testid="learning-tools-rev"
      data-rev={revision}
      data-cue7={transcript.find((c) => c.locator === 7)?.text ?? ""}
    />
  ),
}));

vi.mock("@/components/reading/workspace/VideoClipActions", () => ({
  VideoClipActions: ({ revision }: { revision: number }) => (
    <div data-testid="clip-tools-rev" data-rev={revision} />
  ),
}));

vi.mock("@/components/common/AssistantResponse", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/components/reading/workspace/YouTubeReadingPlayer", () => ({
  YouTubeReadingPlayer(props: {
    onController(controller: unknown): void;
    onTime(seconds: number, duration: number): void;
  }) {
    const onControllerRef = React.useRef(props.onController);
    const onTimeRef = React.useRef(props.onTime);
    onControllerRef.current = props.onController;
    onTimeRef.current = props.onTime;
    mocks.onTime = (seconds: number, duration: number) => onTimeRef.current(seconds, duration);
    React.useEffect(() => {
      onControllerRef.current({
        currentTime: () => mocks.currentTime,
        duration: () => 300,
        seek: (seconds: number) => mocks.seeks.push(seconds),
        play: () => {
          mocks.plays += 1;
        },
        pause: () => {
          mocks.pauses += 1;
        },
        tracksPosition: true,
      });
      onTimeRef.current(mocks.currentTime, 300);
    }, []);
    return <div data-testid="yt-player-v10" />;
  },
}));

const sampleMaterial: ReadingLibraryMaterial = {
  material_id: "example-material",
  content_id: "c-v10",
  filename: "bayesian.mp4",
  title: "Conditional Probability",
  source_kind: "youtube",
  source_url: "https://www.youtube.com/watch?v=JGeTcRfKgBo",
  mime: "video/youtube",
  render_mode: "video",
  cover_url: "",
  duration_seconds: 300,
  status: "ready",
  progress: 1,
  error_code: "",
  error_detail: "",
  created_at: 1,
  updated_at: 1,
  last_opened_at: 1,
  unit_count: 2,
};

const refs = [
  { locator: 7, title: "00:42", source_href: "#t=42.125" },
  { locator: 12, title: "02:00", source_href: "#t=120" },
];

const transcript: TranscriptRow[] = [
  { locator: 7, title: "00:42", text: "使用贝叶思公式。", sourceHref: "#t=42.125", loaded: true },
  { locator: 12, title: "02:00", text: "继续看条件概率示例。", sourceHref: "#t=120", loaded: true },
];

beforeEach(() => {
  cleanup();
  updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "local-owner" });
  vi.resetAllMocks();
  clearTranscriptCache();
  mocks.seeks = [];
  mocks.plays = 0;
  mocks.pauses = 0;
  mocks.currentTime = 120;
  mocks.onTime = null;
  mocks.seenRevisions = [];
  mocks.material = null;
  mocks.getPosition.mockResolvedValue({ locator: 12, source_anchor: "#t=120" });
  mocks.savePosition.mockResolvedValue(undefined);
  mocks.listBookmarks.mockResolvedValue([]);
  mocks.getSubtitleCueDetail.mockResolvedValue(correctionSample.initial as SubtitleCueDetail);
  mocks.patchSubtitleCueText.mockResolvedValue(correctionSample.saved as SubtitleCueDetail);
  mocks.getVideoStudyResult.mockResolvedValue({
    material_id: "example-material",
    turn_id: "turn-old",
    revision: 4,
    current_revision: 4,
    status: "completed",
    answer: "基于旧字幕的要点",
    article_id: "",
    coverage: null,
  });
  mocks.getCoWriterDocument.mockResolvedValue(null);
});

afterEach(async () => {
  cleanup();
  await act(async () => {
    updateRecoveryPrincipal(null);
  });
});

describe("V10 per-cue subtitle proofreading, replay, history, and 409 conflicts", () => {
  it("keeps cue details lazy on mount, replays using start/end seconds without losing original position", async () => {
    render(
      <MediaReadingStage
        revision={4}
        onRefresh={async () => undefined}
        material={sampleMaterial}
        title="Conditional Probability"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={12}
        onLocatorChange={vi.fn()}
      />,
    );

    await waitFor(() => expect(mocks.getPosition).toHaveBeenCalled());
    // Must not fetch per-cue details upfront.
    expect(mocks.getSubtitleCueDetail).not.toHaveBeenCalled();

    const cue7Row = screen.getByText("使用贝叶思公式。").closest("[data-cue-row='7']")!;
    const replayBtn = cue7Row.querySelector("button[data-cue-action='replay']")!;
    fireEvent.click(replayBtn);

    await waitFor(() => expect(mocks.getSubtitleCueDetail).toHaveBeenCalledWith("example-material", 7, expect.anything()));
    expect(mocks.seeks).toContain(42.125);
    expect(mocks.plays).toBeGreaterThanOrEqual(1);
    expect(screen.getByTestId("cue-replay-banner")).toHaveTextContent("正在回听第 7 句");

    const savesBeforeTick = mocks.savePosition.mock.calls.length;
    // Playback advances to end_seconds (45.5) -> pauses, restores 120s without saving replay time as study position.
    await act(async () => {
      mocks.onTime?.(45.6, 300);
    });

    expect(mocks.pauses).toBeGreaterThanOrEqual(1);
    expect(mocks.seeks.at(-1)).toBe(120);
    expect(mocks.savePosition.mock.calls.length).toBe(savesBeforeTick);
    expect(screen.queryByTestId("cue-replay-banner")).toBeNull();
  });

  it("handles missing end_seconds cleanly during replay until user manually stops", async () => {
    mocks.getSubtitleCueDetail.mockResolvedValue({
      ...(correctionSample.initial as SubtitleCueDetail),
      end_seconds: null,
      end_source: "unknown",
    });

    render(
      <MediaReadingStage
        revision={4}
        onRefresh={async () => undefined}
        material={sampleMaterial}
        title="Conditional Probability"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={12}
        onLocatorChange={vi.fn()}
      />,
    );
    await waitFor(() => expect(mocks.getPosition).toHaveBeenCalled());

    const cue7Row = screen.getByText("使用贝叶思公式。").closest("[data-cue-row='7']")!;
    fireEvent.click(cue7Row.querySelector("button[data-cue-action='replay']")!);

    await waitFor(() => expect(screen.getByTestId("cue-replay-banner")).toHaveTextContent("缺少结束时间"));
    fireEvent.click(screen.getByTestId("cue-stop-replay-btn"));
    expect(mocks.seeks.at(-1)).toBe(120);
    expect(mocks.pauses).toBeGreaterThanOrEqual(1);
  });

  it("edits a single cue via PATCH, updates transcript & child revisions in place without seeking, and views previous revision snapshot", async () => {
    const onCueSaved = vi.fn();
    render(
      <MediaReadingStage
        revision={4}
        onRefresh={async () => undefined}
        material={sampleMaterial}
        title="Conditional Probability"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={12}
        onLocatorChange={vi.fn()}
        onSubtitleCueSaved={onCueSaved}
      />,
    );
    await waitFor(() => expect(mocks.getPosition).toHaveBeenCalled());
    const seeksBeforeEdit = [...mocks.seeks];

    const cue7Row = screen.getByText("使用贝叶思公式。").closest("[data-cue-row='7']")!;
    fireEvent.click(cue7Row.querySelector("button[data-cue-action='edit']")!);

    await waitFor(() => expect(screen.getByTestId("cue-edit-textarea")).toHaveValue("使用贝叶思公式。"));
    const panel = screen.getByTestId("subtitle-cue-panel");
    expect(panel).toHaveTextContent("原轨来源：本地 Whisper 转录");
    expect(panel).toHaveTextContent("第 4 版");

    fireEvent.change(screen.getByTestId("cue-edit-textarea"), { target: { value: "使用贝叶斯公式。" } });
    fireEvent.click(screen.getByTestId("cue-save-btn"));

    await waitFor(() => expect(mocks.patchSubtitleCueText).toHaveBeenCalledWith("example-material", 7, 4, "使用贝叶斯公式。"));
    expect(onCueSaved).toHaveBeenCalledWith(correctionSample.saved);
    expect(screen.queryByTestId("learning-tools-rev")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("media-workbench-tab-sources"));
    expect(screen.getByTestId("learning-tools-rev")).toHaveAttribute("data-rev", "5");
    expect(screen.getByTestId("learning-tools-rev")).toHaveAttribute("data-cue7", "使用贝叶斯公式。");
    expect(screen.getByTestId("course-tools-rev")).toHaveAttribute("data-rev", "5");
    fireEvent.click(screen.getByTestId("media-workbench-tab-notes"));
    expect(screen.getByTestId("clip-tools-rev")).toHaveAttribute("data-rev", "5");
    // Older study result immediately surfaces revision outdated notice while staying preserved.
    fireEvent.click(screen.getByTestId("media-workbench-tab-ai"));
    expect(await screen.findByText(/基于第 4 版字幕生成（当前已修订为第 5 版）/)).toBeVisible();
    fireEvent.click(screen.getByTestId("media-workbench-tab-transcript"));
    // Playback position stayed untouched.
    expect(mocks.seeks).toEqual(seeksBeforeEdit);

    // Switch to 查看修改 and inspect Rev. 4 historical snapshot.
    mocks.getSubtitleCueDetail.mockResolvedValueOnce(correctionSample.initial as SubtitleCueDetail);
    fireEvent.click(panel.querySelector("button:has(svg.lucide-history)")!);
    expect(screen.getByTestId("cue-history-view")).toHaveTextContent("修改前记录（第 4 版 · 本地 Whisper 转录）");
    expect(screen.getByTestId("cue-history-view")).toHaveTextContent("使用贝叶思公式。");

    fireEvent.click(screen.getByTestId("cue-inspect-previous-rev"));
    await waitFor(() =>
      expect(mocks.getSubtitleCueDetail).toHaveBeenCalledWith("example-material", 7, { revision: 4 }),
    );
    expect(screen.getByTestId("cue-historical-snapshot")).toHaveTextContent("第 4 版快照");
  });

  it("preserves user draft on 409 conflicts and allows resolving stale_revision / busy locks", async () => {
    mocks.patchSubtitleCueText
      .mockRejectedValueOnce(new SubtitleCorrectionConflictError("Conflict", "subtitle_revision_changed", 5, 7))
      .mockResolvedValueOnce({
        ...(correctionSample.saved as SubtitleCueDetail),
        revision: 6,
        text: "我的最终校对。",
        previous_source: "user_edit",
        previous_text: "另一个窗口改过。",
        previous_revision: 5,
      });
    mocks.getSubtitleCueDetail
      .mockResolvedValueOnce(correctionSample.initial as SubtitleCueDetail)
      .mockResolvedValueOnce({
        ...(correctionSample.saved as SubtitleCueDetail),
        revision: 5,
        text: "另一个窗口改过。",
      });

    render(
      <MediaReadingStage
        revision={4}
        onRefresh={async () => undefined}
        material={sampleMaterial}
        title="Conditional Probability"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={12}
        onLocatorChange={vi.fn()}
      />,
    );
    await waitFor(() => expect(mocks.getPosition).toHaveBeenCalled());

    const cue7Row = screen.getByText("使用贝叶思公式。").closest("[data-cue-row='7']")!;
    fireEvent.click(cue7Row.querySelector("button[data-cue-action='edit']")!);
    await waitFor(() => expect(screen.getByTestId("cue-edit-textarea")).toHaveValue("使用贝叶思公式。"));

    fireEvent.change(screen.getByTestId("cue-edit-textarea"), { target: { value: "我的最终校对。" } });
    fireEvent.click(screen.getByTestId("cue-save-btn"));

    await waitFor(() => expect(screen.getByTestId("cue-conflict-box")).toBeVisible());
    // Draft stays intact while both versions appear for user choice.
    expect(screen.getByTestId("cue-edit-textarea")).toHaveValue("我的最终校对。");
    expect(screen.getByTestId("cue-conflict-box")).toHaveTextContent("另一个窗口改过。");

    fireEvent.click(screen.getByTestId("cue-conflict-keep-draft"));
    await waitFor(() =>
      expect(mocks.patchSubtitleCueText).toHaveBeenLastCalledWith("example-material", 7, 5, "我的最终校对。"),
    );
    fireEvent.click(screen.getByTestId("media-workbench-tab-sources"));
    expect(screen.getByTestId("learning-tools-rev")).toHaveAttribute("data-rev", "6");
    fireEvent.click(screen.getByTestId("media-workbench-tab-transcript"));

    // Also test transcription_in_progress 409 retains draft cleanly.
    mocks.patchSubtitleCueText.mockRejectedValueOnce(
      new SubtitleCorrectionConflictError("Busy", "transcription_in_progress", null, 7),
    );
    fireEvent.change(screen.getByTestId("cue-edit-textarea"), { target: { value: "暂未保存的草稿" } });
    fireEvent.click(screen.getByTestId("cue-save-btn"));
    await waitFor(() => expect(screen.getByTestId("cue-conflict-busy")).toHaveTextContent("本机转录仍在运行"));
    expect(screen.getByTestId("cue-edit-textarea")).toHaveValue("暂未保存的草稿");
  });

  it("hides editing controls for read-only accounts and handles HTTP 403 gracefully", async () => {
    const { rerender } = render(
      <MediaReadingStage
        revision={4}
        onRefresh={async () => undefined}
        material={sampleMaterial}
        title="Conditional Probability"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={12}
        subtitleEditable={false}
        onLocatorChange={vi.fn()}
      />,
    );
    await waitFor(() => expect(mocks.getPosition).toHaveBeenCalled());

    const cue7Row = screen.getByText("使用贝叶思公式。").closest("[data-cue-row='7']")!;
    expect(cue7Row.querySelector("button[data-cue-action='edit']")).toBeNull();
    expect(cue7Row.querySelector("button[data-cue-action='replay']")).not.toBeNull();
    fireEvent.click(cue7Row.querySelector("button[data-cue-action='history']")!);
    await waitFor(() => expect(screen.getByTestId("subtitle-cue-panel")).toHaveTextContent("只读权限"));

    mocks.patchSubtitleCueText.mockRejectedValueOnce(new ReadingWorkspaceApiError("Forbidden", 403));
    rerender(
      <MediaReadingStage
        revision={4}
        onRefresh={async () => undefined}
        material={sampleMaterial}
        title="Conditional Probability"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={12}
        subtitleEditable
        onLocatorChange={vi.fn()}
      />,
    );
    fireEvent.click(within(screen.getByTestId("subtitle-cue-panel")).getByRole("button", { name: "校对" }));
    fireEvent.click(screen.getByTestId("cue-save-btn"));
    await waitFor(() => expect(screen.getByTestId("subtitle-cue-panel")).toHaveTextContent("只读权限"));
  });

  it("updates transcript cache & ReadingContext revision in useReadingWorkspace on saved cue", async () => {
    mocks.getWorkspace.mockResolvedValue({
      workspace: {
        workspace_id: "ws-v10",
        title: "Course",
        description: "",
        active_material_id: "example-material",
        created_at: 1,
        updated_at: 1,
        tabs: [{ material: sampleMaterial, tab_order: 0, pinned: true, opened: true, added_at: 1 }],
      },
    });
    mocks.listConversations.mockResolvedValue([]);
    mocks.material = {
      material_id: "example-material",
      unit: "segment",
      unit_count: 1,
      revision: 4,
      unit_refs: [{ locator: 7, title: "00:42", source_href: "#t=42.125" }],
    };
    const scope = JSON.stringify([recoveryPrincipal(), activeWorkspaceId()]);
    setCachedTranscript({
      scope,
      materialId: "example-material",
      revision: 4,
      unitCount: 1,
      complete: true,
      loadedRanges: [[1, 1]],
      rows: [{ locator: 7, title: "00:42", text: "使用贝叶思公式。", sourceHref: "#t=42.125", loaded: true }],
    });

    const { result } = renderHook(() => useReadingWorkspace("ws-v10", null));
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => {
      result.current.applySubtitleCueCorrection(correctionSample.saved as SubtitleCueDetail);
    });

    expect(mocks.updateMaterialRevision).toHaveBeenCalledWith("example-material", 5);
    expect(getCachedTranscript(scope, "example-material", 4)).toBeNull();
    expect(getCachedTranscript(scope, "example-material", 5)?.rows[0].text).toBe("使用贝叶斯公式。");
  });
});
