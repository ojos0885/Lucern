import React from "react";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import LearningBrowserPage from "@/components/reading/library/LearningBrowser";
import { BrowserStudySidecar } from "@/components/reading/library/BrowserStudySidecar";
import type { LearningBrowserState } from "@/lib/learning-browser";

const io = vi.hoisted(() => ({
  api: vi.fn(), typed: vi.fn(), put: vi.fn(), get: vi.fn(), page: vi.fn(), stream: vi.fn(),
  digest: vi.fn(), archive: vi.fn(), command: vi.fn(), progress: vi.fn(), params: new URLSearchParams(),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }), useSearchParams: () => io.params,
}));
vi.mock("@/hooks/useVideoLearningText", () => ({ useVideoLearningText: () => (key: string) => key }));
vi.mock("@/lib/reading-workspace-api", () => ({
  openVideoStudy: vi.fn(), videoStudyLookup: async () => ({ saved: false }),
}));
vi.mock("@/lib/api", () => ({ apiUrl: (p: string) => p, apiFetch: io.api }));
vi.mock("@/shared/api/typed-client", () => ({ apiRequest: io.typed }));
vi.mock("@/lib/video-transcription-api", () => ({
  streamBrowserSidecarAsk: io.stream, fetchKeyframeAsDataUrl: vi.fn(), transcribeLectureWavChunk: vi.fn(),
}));
vi.mock("@/lib/learning-library", () => ({ learningLibrary: async () => ({ items: [] }) }));
vi.mock("@/features/video-study/hooks/useLiveAudioAsr", () => ({ useLiveAudioAsr: () => ({}) }));
vi.mock("@/features/video-study/components/SidecarAskPanel", () => ({
  SidecarAskPanel: ({ currentSec, onSeek }: { currentSec: number; onSeek: (s: number) => void }) => (
    <div>
      <output data-testid="time">{currentSec}</output>
      <button data-testid="jump" onClick={() => onSeek(125)} />
      <button data-testid="rewind" onClick={() => onSeek(0)} />
    </div>
  ),
}));
vi.mock("@/components/reading/library/sidecar/LectureNotes", () => ({
  LectureNotes: ({ notes }: { notes: Array<{ text: string }> }) =>
    <output data-testid="notes">{notes.map(n => n.text).join(",")}</output>,
  LectureSubtitles: ({ subtitles }: { subtitles: Array<{ text: string }> }) =>
    <output data-testid="subtitles">{subtitles.length}|{subtitles.at(-1)?.text}</output>,
}));
vi.mock("@/components/reading/library/sidecar/LectureDigest", () => ({
  LectureDigest: () => <div data-testid="digest" />,
}));

const url = "https://www.bilibili.com/video/BV12U4y1V7xH/";
const video = { url, episode: 1, provider: "bilibili" as const, seconds: 0, navigationId: 4 };
const browser: LearningBrowserState = {
  url, video, title: "Lecture", loading: false, canGoBack: false, canGoForward: false,
  error: "", network: "direct",
};
let onState: (state: LearningBrowserState) => void;
const reply = (body: unknown, status = 200) => ({ ok: status === 200, status, json: async () => body });
const snapshot = (count = 1) => reply({
  found: true, updated_at: 10, digest: null, raw_transcript: "", messages: [], subtitles: [],
  notes: Array.from({ length: count }, (_, i) => ({ id: "n" + i, text: "saved" + i, seconds: i })),
});
const cues = (count: number, start = 0) => Array.from({ length: count }, (_, i) => ({
  seq: start + i + 1, text: "line " + (start + i), start_ms: (start + i) * 1000, source: "cc",
}));
const click = (id: string) => fireEvent.click(screen.getByTestId(id));
const value = (id: string) => screen.getByTestId(id).textContent;
const tick = async (ms = 0) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); };
const sidecar = () => <BrowserStudySidecar video={video} title="Lecture" onCommand={io.command}
  onCollapseImmersive={vi.fn()} />;

async function submit(text: string) {
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: text } });
  fireEvent.keyDown(input, { key: "Enter" });
  await tick();
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  io.params = new URLSearchParams();
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("learningBrowser", {
    command: io.command, onState: (fn: typeof onState) => { onState = fn; return () => {}; },
  });
  io.command.mockResolvedValue({ ok: true, state: browser });
  io.get.mockResolvedValue(snapshot());
  io.put.mockImplementation(async body => reply({ ...body, ok: true, updated_at: body.expected_updated_at + 1 }));
  io.page.mockResolvedValue({ total_count: 0, cues: [] });
  io.api.mockImplementation(async (path: string, options: RequestInit) => {
    const body = options?.body ? JSON.parse(String(options.body)) : {};
    if (path.endsWith("/open")) return reply({
      ...video, workspace_id: "W", material_id: "M", canonical_url: url, title: "Lecture",
    });
    if (path.includes("/state?")) return io.get();
    if (path.endsWith("/state")) return io.put(body);
    if (path.endsWith("/digest")) return io.digest(body);
    if (path.endsWith("/save-to-library")) return io.archive(body);
    return reply({});
  });
  io.typed.mockImplementation(async (verb, path, options) => {
    if (path.endsWith("/transcript/cues")) return io.page(options.path.material_id, options.query);
    if (path.endsWith("/checkpoints") && verb === "put") return io.progress(options.body);
    return { items: [], checkpoints: [] };
  });
  io.progress.mockResolvedValue({});
  io.digest.mockResolvedValue(reply({
    title: "Lecture", chapters: [{}], segment_count: 2600, segments: [{}], duration_clock: "43:20",
  }));
  io.archive.mockResolvedValue(reply({ ok: true, read_href: "/guide", material_id: "guide", workspace_id: "W" }));
});
afterEach(async () => {
  cleanup();
  await tick();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("confirmed lecture data", () => {
  it("retains an edit after server quota refusal and merges it on retry", async () => {
    io.put.mockResolvedValueOnce(reply({ detail: { code: "sidecar_quota" } }, 413));
    render(sidecar());
    await tick();
    click("sidecar-tab-notes");
    await submit("never discard");
    await tick(800);
    expect(value("notes")).toContain("never discard");
    expect(value("sidecar-retry")).toContain("150");
    fireEvent.click(within(screen.getByTestId("sidecar-retry")).getByRole("button"));
    await tick();
    await tick(800);
    expect(io.put.mock.calls[1][0].notes).toMatchObject([{ text: "never discard" }, { text: "saved0" }]);
  });

  it("keeps the entire oversized transcript editable instead of truncating it", async () => {
    render(sidecar());
    await tick();
    click("sidecar-tab-digest");
    click("sidecar-toggle-import-btn");
    const box = screen.getByTestId("sidecar-transcript-textarea") as HTMLTextAreaElement;
    const draft = "x".repeat(150001);
    fireEvent.change(box, { target: { value: draft } });
    await tick(800);
    expect(io.put).not.toHaveBeenCalled();
    expect(box.value).toBe(draft);
    expect(value("sidecar-retry")).toContain("150");
    fireEvent.change(box, { target: { value: "corrected" } });
    fireEvent.click(within(screen.getByTestId("sidecar-retry")).getByRole("button"));
    await tick();
    await tick(800);
    expect(io.put.mock.calls[0][0].raw_transcript).toBe("corrected");
  });

  it("loads 2600 cues, then sends the authorized material and saved revision for both operations", async () => {
    io.get.mockResolvedValue(snapshot(61));
    io.page.mockResolvedValueOnce({ total_count: 2600, cues: cues(2000) })
      .mockResolvedValueOnce({ total_count: 2600, cues: cues(600, 2000) });
    render(sidecar());
    await tick();
    click("sidecar-tab-subtitles");
    expect(value("subtitles")).toBe("2600|line 2599");
    expect(io.page.mock.calls).toEqual([["M", { limit: 2000 }], ["M", { offset: 2000, limit: 2000 }]]);
    click("sidecar-tab-digest");
    click("sidecar-build-digest-btn");
    await tick();
    expect(value("sidecar-status-banner")).toContain("43:20");
    click("sidecar-save-library-btn");
    await tick();
    for (const fn of [io.digest, io.archive]) {
      const body = fn.mock.calls[0][0];
      expect(body).toMatchObject({ workspace_id: "W", include_saved: true });
      expect(body.material_id ?? body.source_material_id).toBe("M");
      expect(body.expected_updated_at).toBe(fn === io.digest ? 10 : 11);
      expect(body.segments).toBeUndefined();
      expect(body.blackboard_notes).toBeUndefined();
    }
  });

  it("does not present a failed second page as a complete transcript", async () => {
    io.page.mockResolvedValueOnce({ total_count: 3, cues: cues(2) })
      .mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ total_count: 3, cues: cues(3) });
    render(sidecar());
    await tick();
    fireEvent.click(within(screen.getByRole("alert")).getByRole("button"));
    await tick();
    click("sidecar-tab-subtitles");
    expect(value("subtitles")).toBe("3|line 2");
  });

  it("keeps a retrieval timeout visible after the answer finishes", async () => {
    io.stream.mockImplementation(async (_, callbacks) => {
      callbacks.onStepsSnapshot([{ id: "cross_rag", title: "Materials", status: "skipped",
        detail: "Retrieval timed out. Using current context only." }]);
      callbacks.onDelta("response");
      return true;
    });
    render(sidecar());
    await tick();
    await submit("Question");
    expect(value("sidecar-retrieval-detail")).toContain("timed out");
  });
});

describe("measured playback", () => {
  it("ignores placeholder zero after title changes and saves an explicit rewind", async () => {
    io.params.set("sidecar", "1");
    const player = vi.fn().mockReturnValueOnce(125).mockReturnValue(0);
    io.command.mockImplementation(async (action, payload) => {
      if (action === "read-player-state") return {
        ok: true, state: browser, player: { currentTime: player(), playing: false, duration: 600 },
      };
      if (action === "seek") return { ok: true, state: browser, seconds: payload.seconds };
      return { ok: true, state: browser };
    });
    render(<LearningBrowserPage />);
    await tick();
    await tick(2500);
    expect(io.progress.mock.calls[0][0].current_seconds).toBe(125);
    act(() => onState({ ...browser, title: "changed" }));
    await tick(6000);
    expect(io.progress).toHaveBeenCalledTimes(1);
    click("rewind");
    await tick();
    expect(io.progress.mock.calls[1][0]).toMatchObject({ current_seconds: 0, position_verified: true });
  });

  it("only updates the visible position from successful, measured replies", async () => {
    io.command.mockResolvedValueOnce({ ok: false, seconds: 125, reason: "timeout" })
      .mockResolvedValueOnce({ ok: true, seconds: 124.75 })
      .mockResolvedValueOnce({ ok: false, seconds: 75, reason: "user_scrubbed" });
    render(sidecar());
    await tick();
    for (const display of ["0", "124", "124"]) {
      click("jump");
      await tick();
      expect(value("time")).toBe(display);
    }
  });

  it("does not apply a launch timestamp to the cached page before the requested open completes", async () => {
    io.params.set("t", "125");
    io.params.set("url", url);
    const oldUrl = url + "?p=2";
    const old = { ...browser, url: oldUrl, video: { ...video, navigationId: 3, url: oldUrl, episode: 2 } };
    let release!: () => void;
    const opened = new Promise<void>(resolve => { release = resolve; });
    const seek = vi.fn().mockResolvedValue({ ok: true, seconds: 125 });
    io.command.mockImplementation(async action => {
      if (action === "state") return { ok: true, state: old };
      if (action === "seek") return seek();
      if (action === "open") await opened;
      return { ok: true, state: browser };
    });
    render(<LearningBrowserPage />);
    await tick();
    expect(seek).not.toHaveBeenCalled();
    release();
    await tick();
    expect(seek).toHaveBeenCalledTimes(1);
    expect(io.progress.mock.calls[0][0].canonical_url).toBe(url);
  });

  it("retries not_ready for the same navigation and commits only the measured result", async () => {
    io.params.set("t", "125");
    const seek = vi.fn().mockResolvedValueOnce({ ok: false, reason: "not_ready" })
      .mockResolvedValueOnce({ ok: true, seconds: 124.6 });
    io.command.mockImplementation(async action => action === "seek" ? seek() : { ok: true, state: browser });
    render(<LearningBrowserPage />);
    await tick();
    expect(seek).toHaveBeenCalledTimes(1);
    expect(io.progress).not.toHaveBeenCalled();
    await tick(1200);
    expect(seek).toHaveBeenCalledTimes(2);
    expect(io.progress).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      current_seconds: 124.6, position_verified: true,
    }));
    act(() => onState({ ...browser, title: "new" }));
    await tick(1300);
    expect(seek).toHaveBeenCalledTimes(2);
  });

  it("does not retry over a manual scrub or persist a stale seek target", async () => {
    io.params.set("t", "125");
    const seek = vi.fn().mockResolvedValue({ ok: false, reason: "user_scrubbed", seconds: 44 });
    io.command.mockImplementation(async action => action === "seek" ? seek() : { ok: true, state: browser });
    render(<LearningBrowserPage />);
    await tick();
    await tick(3000);
    act(() => onState({ ...browser, loading: true }));
    act(() => onState(browser));
    await tick();
    expect(seek).toHaveBeenCalledTimes(1);
    expect(io.progress).not.toHaveBeenCalled();
  });
});
