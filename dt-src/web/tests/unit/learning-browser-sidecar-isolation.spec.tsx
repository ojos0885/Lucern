import React from "react";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BrowserStudySidecar } from "@/components/reading/library/BrowserStudySidecar";

const io = vi.hoisted(() => ({
  request: vi.fn(), open: vi.fn(), get: vi.fn(), put: vi.fn(),
  digest: vi.fn(), preview: vi.fn(), archive: vi.fn(), link: vi.fn(),
  frames: vi.fn(), capture: vi.fn(), append: vi.fn(),
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/api", () => ({ apiUrl: (path: string) => path, apiFetch: io.request }));
vi.mock("@/lib/learning-library", () => ({ learningLibrary: async () => ({ items: [] }) }));
vi.mock("@/lib/closed-loop-api", () => ({ batchDecideStagedCards: vi.fn(), convertAnnotationToCard: vi.fn() }));
vi.mock("@/features/video-study/api", () => ({
  appendMaterialTranscriptCues: io.append,
  listMaterialTranscriptCues: async () => ({ cues: [] }),
  autoCaptureMaterialKeyframe: io.capture,
  fetchMaterialKeyframes: io.frames,
  linkSidecarToWorkspace: io.link,
}));
vi.mock("@/features/video-study/hooks/useLiveAudioAsr", () => ({ useLiveAudioAsr: () => ({}) }));
vi.mock("@/features/video-study/components/SidecarAskPanel", () => ({
  SidecarAskPanel: ({ linkedWorkspaceId, onLinkWorkspace }: {
    linkedWorkspaceId?: string; onLinkWorkspace: (id: string) => void;
  }) => <button data-testid="link" onClick={() => onLinkWorkspace("W2")}>{linkedWorkspaceId}</button>,
}));
vi.mock("@/features/video-study/components/LectureTimelineView", () => ({
  LectureTimelineView: ({ keyframes, onToggleAutoBoard }: {
    keyframes: { id: string }[]; onToggleAutoBoard: (enabled: boolean) => void;
  }) => <button data-testid="frames" onClick={() => onToggleAutoBoard(false)}>
    {keyframes.map(frame => frame.id).join(",")}
  </button>,
}));
vi.mock("@/components/reading/library/sidecar/LectureDigest", () => ({
  LectureDigest: ({ digest }: { digest: { title: string } }) => <div data-testid="digest">{digest.title}</div>,
}));
vi.mock("@/features/video-study/components/CardStagingPreview", () => ({
  CardStagingPreview: () => <div data-testid="preview" />,
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => { resolve = done; });
  return { promise, resolve };
}

const reply = (body: unknown, status = 200) => ({ ok: status < 400, status, json: async () => body });
const state = (revision = 1, text = "existing") => reply({
  found: true, updated_at: revision, notes: [{ id: "saved", seconds: 0, text }],
  subtitles: [], messages: [], digest: null, raw_transcript: "",
});
const url = (episode: number) => "https://www.bilibili.com/video/BV1xx411c7mD?p=" + episode;
const context = (episode: number) => ({
  provider: "bilibili", title: "Lecture", canonical_url: url(episode),
  material_id: "bili_BV1xx411c7mD_p" + episode, workspace_id: "W1", episode,
});
const command = vi.fn(async () => ({ ok: true }));
const sidecar = (episode: number, navigationId = episode, boardGeneration = 7, boardEnabled?: boolean) => (
  <BrowserStudySidecar
    video={{ url: url(episode), episode, seconds: 0, provider: "bilibili",
      lectureKey: url(episode), navigationId, boardGeneration }}
    title="Lecture" boardEnabled={boardEnabled} onCommand={command} onCollapseImmersive={vi.fn()}
  />
);
type Listener = (event: Record<string, unknown>) => void;
const listeners = new Set<Listener>();
function emit(event: Record<string, unknown>) {
  act(() => { for (const listener of listeners) listener(event); });
}
function cue(episode: number, text: string, seconds = 1) {
  emit({ type: "subtitle-cue", text, seconds, navigationId: episode, lectureKey: url(episode) });
}
async function tick(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}
const click = (id: string) => fireEvent.click(screen.getByTestId(id));
async function note(text: string) {
  click("sidecar-tab-notes");
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: text } });
  fireEvent.keyDown(input, { key: "Enter" });
  await tick();
}
function retry() {
  fireEvent.click(within(screen.getByTestId("sidecar-retry")).getByRole("button"));
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  vi.stubGlobal("learningBrowser", {
    onEvent: (fn: Listener) => {
      listeners.add(fn);
      return () => { listeners.delete(fn); };
    },
  });
  io.request.mockImplementation((path: string, options: RequestInit) => {
    const body = options.body ? JSON.parse(String(options.body)) : {};
    if (path.endsWith("/open")) return io.open(body);
    if (path.includes("/state?")) return io.get(new URLSearchParams(path.split("?")[1]));
    if (path.endsWith("/state") && options.method === "PUT") return io.put(body);
    if (path.endsWith("/digest")) return io.digest(body);
    if (path.endsWith("/generate-cards")) return io.preview(body);
    if (path.endsWith("/save-to-library")) return io.archive(body);
    throw new Error("Unexpected request " + path);
  });
  io.open.mockImplementation(async ({ episode }) => reply(context(episode)));
  io.get.mockImplementation(async () => state());
  io.put.mockImplementation(async body => reply({ ...body, ok: true, updated_at: body.expected_updated_at + 1 }));
  io.frames.mockResolvedValue([]);
  io.link.mockResolvedValue({ ok: true, workspace_id: "W2" });
  io.append.mockImplementation(async (_id, rows) => ({ inserted_count: rows.length }));
});

afterEach(async () => {
  cleanup();
  await tick();
  expect(listeners.size).toBe(0);
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("lecture sidecar ownership and persistence", () => {
  it("drains the original material at 1499 ms, including batches larger than 120 cues", async () => {
    const view = render(sidecar(1));
    await tick();
    act(() => { for (let i = 0; i < 121; i++) cue(1, "A" + i, i); });
    await tick(1499);
    expect(io.append).not.toHaveBeenCalled();
    view.rerender(sidecar(2));
    await tick();
    cue(1, "stale");
    cue(2, "B");
    await tick(1500);
    expect(io.append.mock.calls.map(([id, rows]) => [id, rows.length, rows[0].text])).toEqual([
      [context(1).material_id, 120, "A0"], [context(1).material_id, 1, "A120"],
      [context(2).material_id, 1, "B"],
    ]);
  });

  it("binds a pre-lookup batch only to the same navigation, even after leaving", async () => {
    const lookup = deferred<ReturnType<typeof reply>>();
    io.open.mockReturnValueOnce(lookup.promise);
    const view = render(sidecar(1));
    cue(1, "pending");
    await tick(1499);
    view.rerender(sidecar(2));
    await tick(1500);
    expect(io.append).not.toHaveBeenCalled();
    lookup.resolve(reply(context(1)));
    await tick();
    expect(io.append).toHaveBeenCalledTimes(1);
    expect(io.append.mock.calls[0].slice(0, 2)).toEqual([
      context(1).material_id, [expect.objectContaining({ text: "pending" })],
    ]);
    expect(io.put.mock.calls[0][0].material_id).toBe(context(1).material_id);
  });

  it("never creates a passive binding or releases pending cues into a new material", async () => {
    io.open.mockResolvedValueOnce(reply({}, 404));
    const view = render(sidecar(1));
    await tick();
    cue(1, "no binding");
    await tick(1500);
    view.rerender(sidecar(2));
    await tick();
    cue(2, "bound");
    await tick(1500);
    expect(io.open.mock.calls.map(([body]) => body.create)).toEqual([false, false]);
    expect(io.append).toHaveBeenCalledExactlyOnceWith(context(2).material_id,
      [expect.objectContaining({ text: "bound" })], expect.anything());
  });

  it("keeps GET 503 deltas local until a retry can merge the server's notes", async () => {
    io.get.mockResolvedValueOnce(reply({}, 503)).mockResolvedValueOnce(state(12));
    render(sidecar(1));
    await tick();
    cue(1, "local subtitle");
    await note("local note");
    await tick(2000);
    expect(io.put).not.toHaveBeenCalled();
    expect(io.append).not.toHaveBeenCalled();
    retry();
    await tick();
    expect(screen.queryByTestId("sidecar-retry")).toBeNull();
    await tick(800);
    expect(io.put).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      expected_updated_at: 12,
      notes: [expect.objectContaining({ text: "local note" }), expect.objectContaining({ text: "existing" })],
      subtitles: [expect.objectContaining({ text: "local subtitle" })],
    }));
    expect(io.append).toHaveBeenCalledTimes(1);
  });

  it("queues the final snapshot on collapse at 799 ms with a create-only precondition", async () => {
    io.get.mockResolvedValueOnce(reply({ found: false, updated_at: null }));
    const view = render(sidecar(1));
    await tick();
    await note("before close");
    await tick(799);
    expect(io.put).not.toHaveBeenCalled();
    view.unmount();
    await tick();
    expect(io.put).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      expected_updated_at: 0, notes: [expect.objectContaining({ text: "before close" })],
    }));
  });

  it("serializes slow saves, advances the version and gates a same-material reopen", async () => {
    const first = deferred<ReturnType<typeof reply>>();
    io.put.mockReturnValueOnce(first.promise);
    const view = render(sidecar(1));
    await tick();
    await note("older");
    await tick(800);
    await note("newer");
    await tick(800);
    view.unmount();
    render(sidecar(1, 3));
    await tick();
    expect(io.put).toHaveBeenCalledTimes(1);
    expect(io.get).toHaveBeenCalledTimes(1);
    first.resolve(reply({ ...context(1), ok: true, updated_at: 42 }));
    await tick();
    expect(io.put).toHaveBeenCalledTimes(2);
    expect(io.put.mock.calls[1][0]).toMatchObject({
      expected_updated_at: 42, notes: [{ text: "newer" }, { text: "older" }, { text: "existing" }],
    });
    expect(io.get).toHaveBeenCalledTimes(2);
  });

  it("finishes a pending read after collapse before merging a submitted note", async () => {
    const read = deferred<ReturnType<typeof reply>>();
    io.get.mockReturnValueOnce(read.promise);
    const view = render(sidecar(1));
    await tick();
    await note("pending read");
    await tick(799);
    view.unmount();
    await tick();
    expect(io.put).not.toHaveBeenCalled();
    read.resolve(state(30));
    await tick();
    expect(io.put.mock.calls[0][0]).toMatchObject({
      expected_updated_at: 30, notes: [{ text: "pending read" }, { text: "existing" }],
    });
  });

  it("recovers offline cues and deltas on a successful reopen of their material only", async () => {
    io.get.mockResolvedValueOnce(reply({}, 503));
    const view = render(sidecar(1));
    await tick();
    cue(1, "offline");
    await note("retain this");
    view.rerender(sidecar(2));
    await tick(2000);
    expect(io.put).not.toHaveBeenCalled();
    expect(io.append).not.toHaveBeenCalled();
    view.rerender(sidecar(1, 3));
    await tick();
    await tick(1500);
    expect(io.append).toHaveBeenCalledExactlyOnceWith(context(1).material_id,
      [expect.objectContaining({ text: "offline" })], expect.anything());
    expect(io.put.mock.calls[0][0]).toMatchObject({
      material_id: context(1).material_id, notes: [{ text: "retain this" }, { text: "existing" }],
      subtitles: [{ text: "offline" }],
    });
  });

  it("rebases only local edits after a rejected revision", async () => {
    io.put.mockResolvedValueOnce(reply({}, 409));
    io.get.mockResolvedValueOnce(state()).mockResolvedValueOnce(state(7, "another editor"));
    render(sidecar(1));
    await tick();
    await note("this editor");
    await tick(800);
    expect(io.put).toHaveBeenCalledTimes(1);
    retry();
    await tick();
    await tick(800);
    expect(io.put.mock.calls[1][0]).toMatchObject({
      expected_updated_at: 7, notes: [{ text: "this editor" }, { text: "another editor" }],
    });
  });

  it("rejects late digest, preview, archive and workspace results across A -> B -> A", async () => {
    const digest = deferred<ReturnType<typeof reply>>();
    const preview = deferred<ReturnType<typeof reply>>();
    const archive = deferred<ReturnType<typeof reply>>();
    const link = deferred<unknown>();
    const fresh = deferred<ReturnType<typeof reply>>();
    io.digest.mockReturnValueOnce(digest.promise).mockReturnValueOnce(fresh.promise);
    io.preview.mockReturnValueOnce(preview.promise);
    io.archive.mockReturnValueOnce(archive.promise);
    io.link.mockReturnValueOnce(link.promise);
    const view = render(sidecar(1));
    await tick();
    click("link");
    click("sidecar-tab-digest");
    click("sidecar-build-digest-btn");
    click("sidecar-batch-fsrs-btn");
    click("sidecar-save-library-btn");
    await tick();
    for (const fn of [io.link, io.digest, io.preview, io.archive]) expect(fn).toHaveBeenCalledTimes(1);

    view.rerender(sidecar(2));
    await tick();
    view.rerender(sidecar(1, 3));
    await tick();
    click("sidecar-tab-digest");
    click("sidecar-build-digest-btn");
    await tick();
    digest.resolve(reply({ title: "delayed", chapters: [{}] }));
    preview.resolve(reply({ cards: [{ id: "old" }] }));
    link.resolve({ ok: true, workspace_id: "W2" });
    archive.resolve(reply({ ok: true, workspace_id: "W1", material_id: "guide", read_href: "/old" }));
    await tick();
    expect(screen.queryByTestId("digest")).toBeNull();
    expect(screen.queryByTestId("preview")).toBeNull();
    expect(document.querySelector('a[href="/old"]')).toBeNull();
    expect((screen.getByTestId("sidecar-build-digest-btn") as HTMLButtonElement).disabled).toBe(true);
    fresh.resolve(reply({ title: "fresh", chapters: [{}] }));
    await tick();
    expect(screen.getByTestId("digest").textContent).toBe("fresh");
    click("sidecar-tab-ask");
    await tick();
    expect(screen.getByTestId("link").textContent).toBe("W1");
  });

  it("switches the resolved binding immediately and never links to a partial archive", async () => {
    io.archive.mockResolvedValueOnce(reply({ detail: { stage: "workspace" } }, 503))
      .mockResolvedValueOnce(reply({ ok: true, workspace_id: "W2", material_id: "guide", read_href: "/guide" }));
    render(sidecar(1));
    await tick();
    click("link");
    await tick();
    expect(screen.getByTestId("link").textContent).toBe("W2");
    expect(io.get.mock.calls[1][0].get("workspace_id")).toBe("W2");
    await note("linked");
    await tick(800);
    expect(io.put.mock.calls[0][0].workspace_id).toBe("W2");
    click("sidecar-tab-digest");
    click("sidecar-save-library-btn");
    await tick();
    expect(screen.getByTestId("sidecar-status-banner")).toBeTruthy();
    expect(document.querySelector('a[href="/guide"]')).toBeNull();
    click("sidecar-save-library-btn");
    await tick();
    expect(document.querySelector('a[href="/guide"]')).toBeTruthy();
    expect(io.open).toHaveBeenCalledTimes(1);
    expect(io.archive.mock.calls[0][0]).toMatchObject({
      workspace_id: "W2", source_material_id: context(1).material_id,
    });
    expect(io.archive.mock.calls[1]).toEqual(io.archive.mock.calls[0]);
  });

  it("clears boards synchronously and ignores the previous navigation's frame list", async () => {
    const late = deferred<unknown[]>();
    io.frames.mockResolvedValueOnce([{ id: "A" }]).mockReturnValueOnce(late.promise);
    const view = render(sidecar(1));
    await tick();
    click("sidecar-tab-boards");
    await tick();
    expect(screen.getByTestId("frames").textContent).toBe("A");
    view.rerender(sidecar(2));
    click("sidecar-tab-boards");
    await tick();
    expect(screen.getByTestId("frames").textContent).toBe("");
    view.rerender(sidecar(1, 3));
    click("sidecar-tab-boards");
    await tick();
    late.resolve([{ id: "B" }]);
    await tick();
    expect(screen.getByTestId("frames").textContent).toBe("");
  });

  it("drops stale board identities and receipts, including a stop during capture", async () => {
    const list = deferred<unknown[]>();
    const first = deferred<unknown>();
    io.frames.mockReturnValueOnce(list.promise);
    io.capture.mockReturnValueOnce(first.promise)
      .mockResolvedValue({ accepted: true, keyframe: { id: "current", timestamp: 3 } });
    const view = render(sidecar(1));
    await tick();
    const event = { type: "auto-board-frame", lectureKey: url(1), navigationId: 1,
      boardGeneration: 7, frame: { base64: "abc", seconds: 3 } };
    emit({ ...event, navigationId: 0 });
    emit({ ...event, lectureKey: url(2) });
    emit({ ...event, boardGeneration: 6 });
    expect(io.capture).not.toHaveBeenCalled();
    emit(event);
    expect(io.capture).toHaveBeenCalledTimes(1);
    view.rerender(sidecar(1, 1, 8));
    first.resolve({ accepted: true, keyframe: { id: "stopped", timestamp: 1 } });
    click("sidecar-tab-boards");
    await tick();
    emit(event);
    emit({ ...event, boardGeneration: 8 });
    await tick();
    list.resolve([]);
    await tick();
    expect(screen.getByTestId("frames").textContent).toBe("current");
    click("frames");
    emit({ ...event, boardGeneration: 8 });
    view.rerender(sidecar(2, 2, 9, false));
    await tick();
    emit({ ...event, navigationId: 2, lectureKey: url(2), boardGeneration: 9 });
    expect(io.capture).toHaveBeenCalledTimes(2);
  });
});
