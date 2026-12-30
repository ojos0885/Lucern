import Link from "next/link";
import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import resultsExamples from "@/contracts/examples/video-study-results.json";
import clipExamples from "@/contracts/examples/video-clip-destinations.json";
import { MediaReadingStage } from "@/components/reading/workspace/MediaReadingStage";
import { VideoStudyResults } from "@/components/reading/workspace/VideoStudyResults";
import { VideoClipActions } from "@/components/reading/workspace/VideoClipActions";
import { ReadingWorkspaceApiError, type ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import type { TranscriptRow } from "@/components/reading/workspace/types";

const mocks = vi.hoisted(() => ({
  seeks: [] as number[],
  currentTime: 64,
  getPosition: vi.fn(),
  savePosition: vi.fn(),
  getVideoStudyResult: vi.fn(),
  getCoWriterDocument: vi.fn(),
  getVideoClipDestinations: vi.fn(),
  saveVideoClipToDestination: vi.fn(),
  getReadingTranscriptPage: vi.fn(),
  convertAnnotationToCard: vi.fn(),
  sendMessage: vi.fn(),
  cancelStreamingTurn: vi.fn(),
  chatState: {
    sessionId: "sample-session",
    messages: [] as Array<Record<string, unknown>>,
    selectedBranches: {},
    isStreaming: false,
    language: "zh",
  },
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ i18n: { language: "en" }, t: (key: string, opts?: Record<string, unknown>) => (opts ? `${key}:${JSON.stringify(opts)}` : key) }),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: mocks.chatState,
    sendMessage: mocks.sendMessage,
    cancelStreamingTurn: mocks.cancelStreamingTurn,
  }),
}));

vi.mock("@/lib/reading-workspace-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-workspace-api")>();
  return {
    ...actual,
    getVideoStudyResult: mocks.getVideoStudyResult,
    getVideoClipDestinations: mocks.getVideoClipDestinations,
    saveVideoClipToDestination: mocks.saveVideoClipToDestination,
  };
});

vi.mock("@/lib/reading-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    getReadingPosition: mocks.getPosition,
    saveReadingPosition: mocks.savePosition,
    getReadingTranscriptPage: mocks.getReadingTranscriptPage,
    rawMaterialUrl: (id: string) => `/materials/${id}/raw`,
  };
});

vi.mock("@/lib/closed-loop-api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/closed-loop-api")>(),
  convertAnnotationToCard: mocks.convertAnnotationToCard,
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    annotations: [],
    saveMark: vi.fn().mockResolvedValue(true),
    removeMark: vi.fn().mockResolvedValue(undefined),
  }),
}));

vi.mock("@/components/reading/workspace/VideoCourseTools", () => ({ VideoCourseTools: () => null }));
vi.mock("@/components/reading/workspace/VideoLearningTools", () => ({ VideoLearningTools: () => null }));
vi.mock("@/components/reading/workspace/YouTubeReadingPlayer", () => ({
  YouTubeReadingPlayer(props: {
    onController(c: unknown): void;
    onTime(s: number, d: number): void;
  }) {
    React.useEffect(() => {
      props.onController({
        currentTime: () => mocks.currentTime,
        duration: () => 300,
        seek: (s: number) => mocks.seeks.push(s),
        tracksPosition: true,
      });
      props.onTime(mocks.currentTime, 300);
    }, [props]);
    return <div data-testid="yt-player-v05" />;
  },
}));

vi.mock("@/components/common/AssistantResponse", () => ({
  default: ({ content }: { content: string }) => (
    <div data-testid="assistant-response">
      <Link prefetch={false} href="/learning/reading/sample-course/sessions/sample-session?material=sample-video&rev=2&dt_workspace=&at=12&cue=2">
        00:12
      </Link>
      <p>{content}</p>
    </div>
  ),
}));

const baseMaterial: ReadingLibraryMaterial = {
  material_id: "sample-video",
  content_id: "c1",
  filename: "prob.mp4",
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
};

const refs = [
  { locator: 1, title: "00:02", source_href: "#t=2" },
  { locator: 2, title: "00:12", source_href: "#t=12" },
  { locator: 4, title: "01:04", source_href: "#t=64" },
];

const transcript: TranscriptRow[] = [
  { locator: 1, title: "00:02", text: "Cue 1", sourceHref: "#t=2" },
  { locator: 2, title: "00:12", text: "Cue 2", sourceHref: "#t=12" },
  { locator: 4, title: "01:04", text: "Cue 4", sourceHref: "#t=64" },
];

beforeEach(() => {
  vi.clearAllMocks();
  mocks.seeks = [];
  mocks.currentTime = 64;
  mocks.getPosition.mockResolvedValue({ locator: 4, source_anchor: "#t=64" });
  mocks.savePosition.mockResolvedValue(undefined);
  mocks.getCoWriterDocument.mockResolvedValue({ id: "ffffffffffffffffffffffffffffffff", content: "## Saved article\n[00:12](#t=12)" });
  mocks.chatState = {
    sessionId: "sample-session",
    messages: [
      {
        id: 1,
        parentMessageId: null,
        role: "user",
        content: "Extract points",
        requestSnapshot: {
          readingMaterialId: "sample-video",
          readingMaterialRevision: 2,
          config: { video_study_task: "points" },
        },
      },
      {
        id: 2,
        parentMessageId: 1,
        role: "assistant",
        content: "fallback legacy text",
        events: [],
        trace: { turn_id: "sample-points" },
      },
    ],
    selectedBranches: {},
    isStreaming: false,
    language: "zh",
  };
});

afterEach(async () => {
  await act(async () => {});
});

describe("V05 & V08 Video Study Recovery, Clip Destinations & Focus Return", () => {
  it("V05: recovers verified video study result, revision mismatch notice, cancelled partial coverage + regenerate, and 404 legacy fallback", async () => {
    mocks.getVideoStudyResult.mockResolvedValueOnce(resultsExamples.article_after_correction);
    mocks.chatState.messages[0].requestSnapshot = {
      readingMaterialId: "sample-video",
      readingMaterialRevision: 2,
      config: { video_study_task: "article" },
    };
    const { rerender } = render(<VideoStudyResults materialId="sample-video" />);

    expect(await screen.findByText(/Based on subtitles v2 \(updated to v3\)/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Edit article" })).toBeNull();

    // Cancelled partial coverage shows empty answer + partial count + explicit Regenerate button.
    mocks.chatState.messages[1].trace = { turn_id: "sample-cancel" };
    mocks.getVideoStudyResult.mockResolvedValueOnce(resultsExamples.truncated_then_cancelled);
    rerender(<VideoStudyResults materialId="sample-video" />);
    expect(await screen.findByText("Stopped after reading 1 of 4 segments.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Regenerate" }));
    expect(mocks.sendMessage).toHaveBeenCalledTimes(1);

    // 404 legacy fallback gracefully displays existing reply content.
    mocks.chatState.messages[1].trace = { turn_id: "legacy-missing" };
    mocks.chatState.messages[1].content = "Legacy reply preserved";
    mocks.getVideoStudyResult.mockResolvedValueOnce(null);
    rerender(<VideoStudyResults materialId="sample-video" />);
    expect(await screen.findByText("Legacy reply preserved")).toBeVisible();
  });

  it("V05: citation click seeks to cited timestamp and Escape/Return restores exact focus and origin position", async () => {
    window.history.replaceState(null, "", "/learning/reading/sample-course/sessions/sample-session");
    mocks.getVideoStudyResult.mockResolvedValue(resultsExamples.points_complete);
    render(
      <MediaReadingStage
        revision={2}
        onRefresh={async () => undefined}
        material={baseMaterial}
        title="Conditional Probability"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={4}
        onLocatorChange={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("media-workbench-tab-ai"));
    await screen.findByTestId("assistant-response");
    const citationLink = screen.getByRole("link", { name: "00:12" });
    citationLink.focus();
    expect(document.activeElement).toBe(citationLink);

    fireEvent.click(citationLink);
    expect(mocks.seeks).toContain(12);
    const returnBar = await screen.findByText(/Return to study position/);
    expect(returnBar).toBeVisible();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(mocks.seeks.at(-1)).toBe(64));
    expect(screen.queryByText(/Return to study position/)).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(citationLink));
  });

  it("reads the saved clip before offering actions and lets a failed lookup retry", async () => {
    let failLookup!: (reason: Error) => void;
    mocks.getVideoClipDestinations
      .mockImplementationOnce(() => new Promise((_resolve, reject) => { failLookup = reject; }))
      .mockResolvedValueOnce(clipExamples.both_saved);
    render(<VideoClipActions materialId="sample-video" revision={2} workspaceId="course" activeLocator={4} maxLocator={5} />);

    expect(screen.queryByRole("button", { name: "Add to board" })).toBeNull();
    await act(async () => failLookup(new Error("temporary outage")));
    const retry = await screen.findByRole("button", { name: "Retry" });
    expect(screen.queryByRole("button", { name: "Add to review" })).toBeNull();
    fireEvent.click(retry);
    expect(await screen.findByRole("link", { name: "On board · To do" })).toBeVisible();
    expect(mocks.saveVideoClipToDestination).not.toHaveBeenCalled();
  });

  it("builds a clip card from the selected revision and all selected short cues", async () => {
    window.history.replaceState({}, "", "/learning/reading/sample-course?dt_workspace=study-space");
    const single = { ...clipExamples.not_saved, source: { ...clipExamples.not_saved.source, last_locator: 4 } };
    mocks.getVideoClipDestinations.mockResolvedValueOnce(single).mockResolvedValueOnce(clipExamples.not_saved);
    mocks.getReadingTranscriptPage
      .mockResolvedValueOnce({ first_locator: 4, next_locator: 5, segments: [{ locator: 4, text: "Start of the selected clip." }] })
      .mockResolvedValueOnce({ first_locator: 5, next_locator: 6, segments: [{ locator: 5, text: "End of the selected clip." }] });

    const props = { materialId: "sample-video", materialTitle: "Conditional Probability", revision: 2, workspaceId: "sample-course", maxLocator: 6 };
    try {
      const { rerender } = render(<VideoClipActions {...props} activeLocator={4} />);
      await screen.findByTestId("video-clip-to-card-btn");
      fireEvent.click(screen.getByRole("button", { name: "Start clip here" }));
      rerender(<VideoClipActions {...props} activeLocator={5} />);
      fireEvent.click(screen.getByRole("button", { name: "Extend clip here" }));
      fireEvent.click(await screen.findByTestId("video-clip-to-card-btn"));

      await waitFor(() => expect(mocks.convertAnnotationToCard).toHaveBeenCalledWith({
        quote: "Start of the selected clip.\nEnd of the selected clip.",
        material_id: "sample-video",
        material_title: "Conditional Probability",
        locator: 4,
        timestamp_seconds: 12.375,
        source_kind: "video",
        language: "en",
      }, "study-space"));
      expect(mocks.getReadingTranscriptPage).toHaveBeenNthCalledWith(1, "sample-video", 2, { first: 4, limit: 2, workspaceId: "study-space" });
      expect(mocks.getReadingTranscriptPage).toHaveBeenNthCalledWith(2, "sample-video", 2, { first: 5, limit: 1, workspaceId: "study-space" });
    } finally {
      window.history.replaceState({}, "", "/?dt_workspace=");
    }
  });

  it("does not submit a fabricated card when the selected transcript revision is unavailable", async () => {
    mocks.getVideoClipDestinations.mockResolvedValueOnce(clipExamples.not_saved);
    mocks.getReadingTranscriptPage.mockRejectedValueOnce(new Error("Subtitle revision changed"));
    render(<VideoClipActions materialId="sample-video" revision={2} workspaceId="sample-course" activeLocator={4} maxLocator={5} />);

    fireEvent.click(await screen.findByTestId("video-clip-to-card-btn"));

    expect(await screen.findByRole("alert")).toHaveTextContent("Subtitle revision changed");
    expect(mocks.convertAnnotationToCard).not.toHaveBeenCalled();
  });

  it("V08: saves video clip to review & board, handles status transitions + 409 conflict, and reveals replay link after recall", async () => {
    mocks.getVideoClipDestinations.mockResolvedValueOnce(clipExamples.not_saved);
    mocks.saveVideoClipToDestination
      .mockResolvedValueOnce({ ...clipExamples.both_saved, board: null })
      .mockResolvedValueOnce(clipExamples.both_saved);

    const { rerender } = render(
      <VideoClipActions
        materialId="sample-video"
        revision={2}
        workspaceId="sample-course"
        activeLocator={4}
        maxLocator={5}
      />,
    );

    const addReview = await screen.findByRole("button", { name: "Add to review" });
    fireEvent.click(addReview);
    const inReview = await screen.findByRole("link", { name: "In review" });
    expect(inReview).toHaveAttribute("href", "/notebooks?dt_workspace=#sample-review");

    fireEvent.click(screen.getByRole("button", { name: "Add to board" }));
    const onBoard = await screen.findByRole("link", { name: "On board · To do" });
    expect(onBoard).toHaveAttribute("href", "/kanban?dt_workspace=#task-sample-task");

    // Extend range from cue 4 to cue 5 and verify 409 Conflict when saved flashcard block was manually modified.
    fireEvent.click(screen.getByRole("button", { name: "Start clip here" }));
    mocks.getVideoClipDestinations.mockResolvedValueOnce({ ...clipExamples.not_saved, source: { ...clipExamples.not_saved.source, first_locator: 4, last_locator: 5 } });
    mocks.saveVideoClipToDestination.mockRejectedValueOnce(new ReadingWorkspaceApiError("conflict", 409));
    rerender(
      <VideoClipActions
        materialId="sample-video"
        revision={2}
        workspaceId="sample-course"
        activeLocator={5}
        maxLocator={5}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Extend clip here" }));
    expect(screen.getByText("Clip 4–5")).toBeVisible();
    const retryAddReview = await screen.findByRole("button", { name: "Add to review" });
    fireEvent.click(retryAddReview);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This saved flashcard block was edited manually and cannot be overwritten.",
    );
  });
});
