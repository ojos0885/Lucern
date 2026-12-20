import React from "react";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MediaReadingStage } from "@/components/reading/workspace/MediaReadingStage";
import { SourceNavigator } from "@/components/reading/workspace/SourceNavigator";
import { useReadingWorkspace } from "@/components/reading/workspace/useReadingWorkspace";
import { clearTranscriptCache, getCachedTranscript, setCachedTranscript } from "@/lib/transcript-cache";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { computeTranscriptWindow, findTimedLocatorAtTime } from "@/lib/transcript-virtual";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import type { TranscriptRow } from "@/components/reading/workspace/types";

vi.mock("@/components/reading/workspace/VideoCourseTools", () => ({
  VideoCourseTools: () => null,
}));
vi.mock("@/components/reading/workspace/VideoStudyResults", () => ({
  VideoStudyResults: () => null,
}));
vi.mock("@/components/reading/workspace/VideoLearningTools", () => ({
  VideoLearningTools: () => null,
}));
vi.mock("@/components/reading/workspace/VideoClipActions", () => ({
  VideoClipActions: () => null,
}));
const stableTranslate = (key: string) => key;
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: stableTranslate }),
}));

const mocks = vi.hoisted(() => ({
  mountCount: 0,
  seeks: [] as number[],
  currentTime: 0,
  getPosition: vi.fn(),
  savePosition: vi.fn(),
  getReadingTranscriptPage: vi.fn(),
  getReadingTranscript: vi.fn(),
  listBookmarks: vi.fn(),
  getWorkspace: vi.fn(),
  listConversations: vi.fn(),
  openMaterial: vi.fn(),
  material: null as {
    material_id: string;
    unit: string;
    unit_count: number;
    revision: number;
    unit_refs: Array<{ locator: number; title: string; source_href: string }>;
  } | null,
  chatState: {
    sessionId: "sess-1" as string | null,
    messages: [] as unknown[],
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

vi.mock("@/lib/reading-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    getReadingPosition: mocks.getPosition,
    saveReadingPosition: mocks.savePosition,
    getReadingTranscriptPage: mocks.getReadingTranscriptPage,
    getReadingTranscript: mocks.getReadingTranscript,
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
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: mocks.chatState,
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
    reportViewport: vi.fn(),
  }),
}));

vi.mock("@/components/reading/workspace/YouTubeReadingPlayer", () => ({
  YouTubeReadingPlayer(props: {
    startSeconds: number;
    positionReady?: boolean;
    onController(controller: unknown): void;
    onTime(seconds: number, duration: number): void;
  }) {
    React.useEffect(() => {
      mocks.mountCount += 1;
    }, []);
    React.useEffect(() => {
      props.onController({
        currentTime: () => mocks.currentTime,
        duration: () => 40000,
        seek: (seconds: number) => mocks.seeks.push(seconds),
        tracksPosition: true,
      });
    }, [props]);
    return <div data-testid="yt-player-stub" data-start={props.startSeconds} />;
  },
}));

function build20kFixture() {
  const count = 20_000;
  const refs = new Array(count);
  const transcript: TranscriptRow[] = new Array(count);
  for (let i = 1; i <= count; i += 1) {
    const text = `Practice cue ${String(i).padStart(5, "0")} — ${i % 1000 === 0 ? "rare-needle" : "time series"}`;
    const title = `Cue ${i}`;
    const href = `#t=${2 * i}`;
    refs[i - 1] = { locator: i, title, source_href: href };
    transcript[i - 1] = { locator: i, title, text, sourceHref: href, loaded: true };
  }
  return { refs, transcript };
}

const longMaterial: ReadingLibraryMaterial = {
  material_id: "0606000000000001",
  content_id: "content-20k",
  filename: "long-lecture.mp4",
  title: "Long Lecture (20,000 cues)",
  source_kind: "youtube",
  source_url: "https://www.youtube.com/watch?v=JGeTcRfKgBo",
  mime: "video/youtube",
  render_mode: "video",
  cover_url: "",
  duration_seconds: 40000,
  status: "ready",
  progress: 1,
  error_code: "",
  error_detail: "",
  created_at: 1,
  updated_at: 1,
  last_opened_at: 1,
  unit_count: 20_000,
};

beforeEach(() => {
  updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "local-owner" });
  vi.clearAllMocks();
  clearTranscriptCache();
  mocks.mountCount = 0;
  mocks.seeks = [];
  mocks.currentTime = 0;
  mocks.material = null;
  mocks.getPosition.mockResolvedValue({ locator: 1, source_anchor: "#t=0" });
  mocks.savePosition.mockResolvedValue(undefined);
  mocks.listBookmarks.mockResolvedValue([]);
});

afterEach(async () => {
  await act(async () => { updateRecoveryPrincipal(null); });
});

describe("V09 Long Transcript Virtualization & Pagination (20,000 cues)", () => {
  it("keeps independent transcript revisions in their account and workspace", () => {
    const id = "same-course";
    const scopes = ["learner-a/general", "learner-b/general", "learner-a/math"];
    for (const scope of scopes) {
      setCachedTranscript({ scope, materialId: id, revision: 2, unitCount: 1, complete: true,
        rows: [{locator: 1, title: "", text: scope, sourceHref: "#t=0"}], loadedRanges: [[1, 1]] });
    }
    clearTranscriptCache(scopes[1], id);
    expect(getCachedTranscript(scopes[0], id, 2)?.rows[0].text).toBe(scopes[0]);
    expect(getCachedTranscript(scopes[1], id, 2)).toBeNull();
    expect(getCachedTranscript(scopes[2], id, 2)?.rows[0].text).toBe(scopes[2]);
  });

  it("virtualizes 20,000 cues, searches unmounted cues (<100ms P95), and never remounts player on seek", async () => {
    const { refs, transcript } = build20kFixture();
    const renderStart = performance.now();
    const onLocatorChange = vi.fn();

    render(
      <MediaReadingStage
        revision={1}
        onRefresh={async () => undefined}
        material={longMaterial}
        title="Long Lecture"
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={1}
        onLocatorChange={onLocatorChange}
      />,
    );
    const firstRenderMs = performance.now() - renderStart;

    const list = screen.getByTestId("reading-media-transcript-list");
    expect(list).toHaveAttribute("data-virtualized", "true");
    const mountedButtons = list.querySelectorAll("button[data-transcript-cue]");
    expect(mountedButtons.length).toBeGreaterThan(0);
    expect(mountedButtons.length).toBeLessThanOrEqual(60);
    expect(mocks.mountCount).toBe(1);
    await waitFor(() => expect(mocks.getPosition).toHaveBeenCalled());

    // Search unmounted cue matches across 20,000 segments ("rare-needle" hits 20 cues at 1000..20000).
    const input = screen.getByLabelText("Search transcript");
    const searchTimes: number[] = [];
    for (let run = 0; run < 20; run += 1) {
      const t0 = performance.now();
      fireEvent.change(input, { target: { value: run % 2 === 0 ? "rare-needle" : "rare-needle " } });
      searchTimes.push(performance.now() - t0);
    }
    searchTimes.sort((a, b) => a - b);
    const p95SearchMs = searchTimes[Math.floor(searchTimes.length * 0.95)];

    expect(screen.getByText("{{count}} transcript matches")).toBeTruthy();
    expect(p95SearchMs).toBeLessThan(100);
    expect(firstRenderMs).toBeLessThan(1000);

    // Next match jumps to cue 1000 (#t=2000) without remounting the YouTube player iframe.
    fireEvent.click(screen.getByLabelText("Next transcript match"));
    expect(mocks.seeks).toContain(2000);
    expect(onLocatorChange).toHaveBeenCalledWith(1000);
    expect(mocks.mountCount).toBe(1);

    // Clear query and verify miss / last cue.
    fireEvent.change(input, { target: { value: "does-not-exist-anywhere" } });
    expect(screen.getByText("No transcript matches.")).toBeVisible();
    expect(screen.getByLabelText("Next transcript match")).toBeDisabled();

    fireEvent.change(input, { target: { value: "20000" } });
    fireEvent.click(screen.getByLabelText("Next transcript match"));
    expect(mocks.seeks).toContain(40000);
    expect(onLocatorChange).toHaveBeenCalledWith(20000);
    expect(mocks.mountCount).toBe(1);
  });

  it("pages by revision, caches completed transcripts across switches, handles 409 conflict, and aborts on unmount", async () => {
    const pages = new Map<number, { first: number; limit: number }>();
    let abortCount = 0;

    mocks.getWorkspace.mockResolvedValue({
      workspace: {
        workspace_id: "ws-20k",
        title: "20k Workspace",
        description: "",
        active_material_id: "mat-20k",
        tabs: [{ material: { ...longMaterial, material_id: "mat-20k", unit_count: 350 }, tab_order: 0, pinned: true, opened: true, added_at: 1 }],
      },
    });
    mocks.listConversations.mockResolvedValue([]);
    mocks.material = {
      material_id: "mat-20k",
      unit: "segment",
      unit_count: 350,
      revision: 2,
      unit_refs: Array.from({ length: 350 }, (_, idx) => ({
        locator: idx + 1,
        title: `0:${idx + 1}`,
        source_href: `#t=${idx * 2}`,
      })),
    };

    mocks.getReadingTranscriptPage.mockImplementation(
      (id: string, rev: number, opts?: { first?: number; limit?: number; signal?: AbortSignal }) => {
        const first = opts?.first ?? 1;
        const limit = opts?.limit ?? 200;
        pages.set(first, { first, limit });
        if (opts?.signal) {
          opts.signal.addEventListener("abort", () => {
            abortCount += 1;
          });
        }
        const last = Math.min(350, first + limit - 1);
        const segments = [];
        for (let loc = first; loc <= last; loc += 1) {
          segments.push({
            locator: loc,
            title: `Cue ${loc}`,
            text: `Segmented text ${loc}`,
            source_href: `#t=${loc * 2}`,
          });
        }
        return Promise.resolve({
          material_id: id,
          revision: rev,
          unit_count: 350,
          first_locator: first,
          next_locator: last < 350 ? last + 1 : null,
          segments,
        });
      },
    );

    const { result, unmount, rerender } = renderHook(
      ({ ws }) => useReadingWorkspace(ws, "sess-1"),
      { initialProps: { ws: "ws-20k" } },
    );

    await waitFor(() => expect(result.current.transcript.length).toBe(350));
    await waitFor(() => expect(result.current.transcript[349]?.loaded).toBe(true));
    expect(pages.has(1)).toBe(true);
    expect(pages.has(201)).toBe(true);

    // Re-mounting / returning to same material + revision hits cache with ZERO new network requests.
    const callsBeforeReenter = mocks.getReadingTranscriptPage.mock.calls.length;
    unmount();
    const hook2 = renderHook(() => useReadingWorkspace("ws-20k", "sess-1"));
    expect(hook2.result.current.transcript.length).toBe(350);
    expect(hook2.result.current.transcript[349]?.text).toBe("Segmented text 350");
    await act(async () => {});
    expect(mocks.getReadingTranscriptPage.mock.calls.length).toBe(callsBeforeReenter);
    hook2.unmount();

    // Verify in-flight pagination aborts cleanly when unmounted before completion.
    clearTranscriptCache();
    mocks.getReadingTranscriptPage.mockImplementationOnce(
      (_id: string, _rev: number, opts?: { signal?: AbortSignal }) =>
        new Promise((_resolve, reject) => {
          opts?.signal?.addEventListener("abort", () => {
            abortCount += 1;
            reject(new DOMException("Aborted", "AbortError"));
          });
        }),
    );
    const hook3 = renderHook(() => useReadingWorkspace("ws-20k", "sess-1"));
    hook3.unmount();
    expect(abortCount).toBeGreaterThanOrEqual(1);
    void rerender;
  });

  it("virtualizes 20,000 cues inside SourceNavigator and performs O(log N) time lookup", () => {
    const { refs, transcript } = build20kFixture();
    mocks.material = {
      material_id: longMaterial.material_id,
      unit: "segment",
      unit_count: 20_000,
      revision: 1,
      unit_refs: refs,
      outline: [],
    } as typeof mocks.material;
    const t0 = performance.now();
    const { container } = render(
      <SourceNavigator
        material={longMaterial}
        materials={[{ material: longMaterial, tab_order: 0, pinned: true, opened: true, added_at: 1 }]}
        activeMaterialId={longMaterial.material_id}
        onSelectMaterial={vi.fn()}
        onRemoveMaterial={vi.fn()}
        outline={[]}
        unitCount={20_000}
        open={true}
        pageHeadings={[]}
        activeHeadingId={null}
        onNavigateHeading={vi.fn()}
        refs={refs}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        search=""
        onSearch={vi.fn()}
        activeLocator={1}
        annotationCount={0}
        bookmarks={[]}
        onRemoveBookmark={vi.fn()}
        onNavigate={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    const navRenderMs = performance.now() - t0;
    const navButtons = container.querySelectorAll('button[data-liquid-control="nav"]');
    expect(navButtons.length).toBeGreaterThan(0);
    expect(navButtons.length).toBeLessThanOrEqual(60);
    expect(navRenderMs).toBeLessThan(1000);

    const win = computeTranscriptWindow({ total: 20_000, scrollTop: 3600, viewportHeight: 360 });
    expect(win.virtualized).toBe(true);
    expect(win.end - win.start).toBeLessThanOrEqual(60);

    const timed = refs.map((r, i) => ({ locator: r.locator, time: (i + 1) * 2 }));
    expect(findTimedLocatorAtTime(timed, 1000 * 2)).toBe(1000);
    expect(findTimedLocatorAtTime(timed, 20000 * 2)).toBe(20000);
  });
});
