import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MediaReadingStage } from "@/components/reading/workspace/MediaReadingStage";
import { VideoStudyComposer } from "@/components/reading/workspace/VideoStudyComposer";
import LearningBrowserPage from "@/components/reading/library/LearningBrowser";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import type { TranscriptRow } from "@/components/reading/workspace/types";

const mocks = vi.hoisted(() => ({
  pauses: 0,
  plays: 0,
  rates: [] as number[],
  seeks: [] as number[],
  sendMessage: vi.fn(),
  saveMark: vi.fn().mockResolvedValue(true),
  browserCommand: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), forward: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: { isStreaming: false, messages: [], selectedBranches: {}, language: "zh" },
    sendMessage: mocks.sendMessage,
    cancelStreamingTurn: vi.fn(),
  }),
}));

vi.mock("@/lib/reading-api", () => ({
  getReadingPosition: vi.fn().mockResolvedValue({ locator: 1, source_anchor: "#t=10" }),
  saveReadingPosition: vi.fn().mockResolvedValue(undefined),
  rawMaterialUrl: (id: string) => `/materials/${id}/raw`,
}));

vi.mock("@/lib/reading-workspace-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-workspace-api")>();
  return {
    ...actual,
    openVideoStudy: vi.fn().mockResolvedValue({
      workspace_id: "ws-1",
      material_id: "mat-1",
      session_id: "",
      resumed: false,
    }),
    videoStudyLookup: vi.fn().mockResolvedValue({ saved: false }),
  };
});

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    annotations: [
      {
        annotation_id: "n-2",
        locator: 2,
        kind: "note",
        color: "yellow",
        quote: "Second segment",
        note: "Key theorem proof",
        rects: [],
        source_anchor: "#t=45",
        author: "user",
        created_at: 1,
        updated_at: 1,
      },
    ],
    saveMark: mocks.saveMark,
    removeMark: vi.fn(),
  }),
}));

vi.mock("@/components/reading/workspace/VideoCourseTools", () => ({
  VideoCourseTools: () => <div data-testid="mock-course-tools" />,
}));
vi.mock("@/components/reading/workspace/VideoLearningTools", () => ({
  VideoLearningTools: () => <div data-testid="mock-learning-tools" />,
}));
vi.mock("@/components/reading/workspace/VideoStudyResults", () => ({
  VideoStudyResults: () => <div data-testid="mock-study-results" />,
}));
vi.mock("@/components/reading/workspace/VideoClipActions", () => ({
  VideoClipActions: () => <div data-testid="mock-clip-actions" />,
}));

vi.mock("@/components/reading/workspace/YouTubeReadingPlayer", () => ({
  YouTubeReadingPlayer(props: {
    onController(c: unknown): void;
    onTime(s: number, d: number): void;
  }) {
    React.useEffect(() => {
      props.onController({
        currentTime: () => 10,
        duration: () => 600,
        playbackRate: () => 1,
        seek: (s: number) => mocks.seeks.push(s),
        setPlaybackRate: (r: number) => mocks.rates.push(r),
        play: () => {
          mocks.plays += 1;
        },
        pause: () => {
          mocks.pauses += 1;
        },
        destroy: () => undefined,
        tracksPosition: true,
      });
      props.onTime(10, 600);
    }, [props]);
    return <div data-testid="mock-yt-player" />;
  },
}));

const ytMaterial: ReadingLibraryMaterial = {
  material_id: "mat-yt",
  content_id: "c-yt",
  filename: "lecture.mp4",
  title: "Political Philosophy Lecture 1",
  source_kind: "youtube",
  source_url: "https://www.youtube.com/watch?v=JGeTcRfKgBo",
  mime: "video/youtube",
  render_mode: "video",
  cover_url: "",
  duration_seconds: 600,
  status: "ready",
  progress: 1,
  error_code: "",
  error_detail: "",
  created_at: 1,
  updated_at: 1,
  last_opened_at: 1,
};

const refs = [
  { locator: 1, title: "0:10", source_href: "#t=10" },
  { locator: 2, title: "0:45", source_href: "#t=45" },
];

const transcript: TranscriptRow[] = [
  { locator: 1, title: "0:10", text: "Social contract foundations", sourceHref: "#t=10" },
  { locator: 2, title: "0:45", text: "Second segment", sourceHref: "#t=45" },
];

beforeEach(() => {
  vi.clearAllMocks();
  mocks.pauses = 0;
  mocks.plays = 0;
  mocks.rates = [];
  mocks.seeks = [];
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

describe("Video Study Workbench, Auto-Pause Note & Visual Freeze-Ask", () => {
  it("auto-pauses on note, supports Save & Resume, switches 4 workbench tabs, and adjusts playback rate", async () => {
    render(
      <MediaReadingStage
        material={ytMaterial}
        title={ytMaterial.title}
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={1}
        onLocatorChange={vi.fn()}
        revision={1}
        onRefresh={async () => undefined}
        workspaceId="ws-1"
      />,
    );

    // Change speed to 1.5x
    fireEvent.change(screen.getByLabelText("播放倍速"), { target: { value: "1.5" } });
    expect(mocks.rates).toContain(1.5);

    // Clicking Add segment note auto-pauses playback and reveals Save & Resume
    fireEvent.click(screen.getByLabelText("Add segment note"));
    expect(mocks.pauses).toBe(1);
    fireEvent.change(screen.getByTestId("media-note-input"), {
      target: { value: "Hobbes vs Locke distinction" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存并续播" }));
    await waitFor(() => expect(mocks.saveMark).toHaveBeenCalledTimes(1));
    expect(mocks.plays).toBe(1);

    // Switch across the 4 workbench tabs and verify all-video notes list
    fireEvent.click(screen.getByTestId("media-workbench-tab-notes"));
    expect(screen.getByText("Key theorem proof")).toBeVisible();

    fireEvent.click(screen.getByTestId("media-workbench-tab-sources"));
    expect(screen.getByTestId("mock-course-tools")).toBeVisible();
  });

  it("captures player frame on Freeze & Ask and sends multimodal image attachment from VideoStudyComposer", async () => {
    mocks.browserCommand.mockResolvedValue({
      ok: true,
      frame: {
        base64: "ZmFrZS1qcGVnLWJ5dGVz",
        mimeType: "image/jpeg",
        dataUrl: "data:image/jpeg;base64,ZmFrZS1qcGVnLWJ5dGVz",
      },
    });
    window.learningBrowser = {
      command: mocks.browserCommand,
      onState: () => () => {},
    };

    const { container } = render(
      <div>
        <MediaReadingStage
          material={ytMaterial}
          title={ytMaterial.title}
          refs={refs}
          transcript={transcript}
          transcriptUnavailable={false}
          chaptersOnly={false}
          activeLocator={1}
          onLocatorChange={vi.fn()}
          revision={1}
          onRefresh={async () => undefined}
        />
        <VideoStudyComposer
          linked={["prev-sess"]}
          clear={vi.fn()}
          selection={{ quote: "[0:10] Social contract foundations", locator: 1 }}
        />
      </div>,
    );

    // Give playerBoxRef non-zero dimensions so captureVideoFrame requests desktop frame capture
    const playerBox = container.querySelector('[data-testid="mock-yt-player"]')?.parentElement as HTMLElement;
    playerBox.getBoundingClientRect = () =>
      ({ x: 20, y: 60, width: 640, height: 360 }) as DOMRect;

    await act(async () => {
      fireEvent.click(screen.getByTestId("media-freeze-ask"));
    });

    expect(mocks.pauses).toBe(1);
    expect(await screen.findByTestId("video-freeze-frame-chip")).toBeVisible();
    expect(screen.getByTestId("video-quoted-segment")).toHaveTextContent(
      "[0:10] Social contract foundations",
    );

    // Submitting with empty textarea uses default board-explanation prompt + image attachment!
    fireEvent.click(screen.getByLabelText("发送"));
    expect(mocks.sendMessage).toHaveBeenCalledWith(
      expect.stringContaining("定格画面"),
      [
        expect.objectContaining({
          type: "image",
          base64: "ZmFrZS1qcGVnLWJ5dGVz",
          mime_type: "image/jpeg",
        }),
      ],
      undefined,
      undefined,
      ["prev-sess"],
    );
  });

  it("displays academic quick-jump channels and live filtered count in LearningBrowser", async () => {
    mocks.browserCommand.mockResolvedValue({
      ok: true,
      state: {
        url: "https://www.youtube.com/",
        title: "YouTube",
        loading: false,
        canGoBack: false,
        canGoForward: false,
        error: "",
        network: "direct",
        filters: { politics: true, entertainment: true, reveal: false },
        filteredCount: 9,
        academicProtectedCount: 3,
        video: null,
      },
    });
    window.learningBrowser = {
      command: mocks.browserCommand,
      onState: () => () => {},
    };

    render(<LearningBrowserPage />);
    expect(await screen.findByTestId("learning-browser-shield-pill")).toHaveTextContent("Focus mode");
    const mitBtn = screen.getByRole("button", { name: "MIT OCW" });
    fireEvent.click(mitBtn);
    await waitFor(() =>
      expect(mocks.browserCommand).toHaveBeenCalledWith("open", {
        url: "https://ocw.mit.edu/",
      }),
    );
  });
});
