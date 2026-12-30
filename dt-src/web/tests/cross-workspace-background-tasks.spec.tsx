import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import {
  clearLiveRuntimeTaskIds,
  completeBackgroundTask,
  getActiveBackgroundTasks,
  hasCompletedBackgroundTask,
  isChatRuntimeMounted,
  liveSessionKeys,
  mountChatRuntime,
  registerBackgroundTask,
  rekeyBackgroundTask,
  resetBackgroundTasksForTest,
  resolveLiveSessionHref,
  setLiveOwnedSessionIds,
  setLiveRuntimeTaskIds,
  unmountChatRuntime,
} from "@/lib/background-tasks";
import { resetNotificationsForTest, subscribeNotifications } from "@/lib/notifications";
import {
  audioBriefCacheKey,
  markAudioBriefModalOpen,
  resetAudioBriefTasksForTest,
  startAudioBriefSynthesis,
} from "@/lib/audio-brief-tasks";
import { registerWorkspaceNavigator } from "@/lib/workspace-scope";
import { initialState, reducer } from "@/features/chat/adapter/reducer";
import BackgroundTaskMonitor from "@/components/common/BackgroundTaskMonitor";
import ToastViewport from "@/components/common/ToastViewport";
import { ReadingBackgroundTasksCapsule } from "@/components/reading/workspace/ReadingBackgroundTasksCapsule";
import WorkspaceSidebar from "@/components/sidebar/WorkspaceSidebar";

initI18n("en");

const mocks = vi.hoisted(() => ({
  pathname: "/settings/general",
  search: "",
  push: vi.fn(),
  listTaskSessions: vi.fn(),
  generateAudioBrief: vi.fn(),
  selectedSessionId: null as string | null,
  sessionStatuses: {} as Record<
    string,
    {
      status: "running";
      activeTurnId?: string;
      workspaceMode?: string | null;
      workspaceId?: string | null;
      readingWorkspaceId?: string | null;
    }
  >,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push }),
  usePathname: () => mocks.pathname,
  useSearchParams: () => new URLSearchParams(mocks.search),
}));

vi.mock("@/lib/session-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/session-api")>();
  return {
    ...actual,
    listSessionPage: async () => ({ sessions: [] }),
    listTaskSessions: (...args: unknown[]) => mocks.listTaskSessions(...args),
  };
});

vi.mock("@/lib/r83-batch4-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/r83-batch4-api")>();
  return {
    ...actual,
    generateAudioBrief: (...args: unknown[]) => mocks.generateAudioBrief(...args),
  };
});

vi.mock("@/shared/auth/auth-expired", () => ({
  readAuthResume: () => null,
  clearAuthResume: vi.fn(),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    newSession: vi.fn(),
    configureSession: vi.fn(),
    cancelStreamingTurn: vi.fn(),
    selectedSessionId: mocks.selectedSessionId,
    sessionStatuses: mocks.sessionStatuses,
    sidebarRefreshToken: 0,
  }),
}));

vi.mock("@/features/ui-layout/slots", () => ({
  LayoutSidebarShell: () => <div data-testid="mock-sidebar-shell" />,
}));

vi.mock("@/components/auth/LogoutButton", () => ({ LogoutButton: () => null }));
vi.mock("@/components/auth/AdminLink", () => ({ AdminLink: () => null }));
vi.mock("@/lib/learning-api", () => ({
  fetchMasteryTopicIndex: vi.fn(async () => []),
}));
vi.mock("@/lib/reading-workspace-api", () => ({
  fetchReadingCollectionIndex: vi.fn(async () => []),
}));

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  url: string;
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  send = vi.fn();

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }

  close() {
    this.readyState = 3;
    this.closed = true;
  }

  emitProgress(payload: Record<string, unknown>) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
}

describe("Cross-Workspace Background Tasks & Reading Capsule", () => {
  const origWebSocket = globalThis.WebSocket;
  let unregisterNav: (() => void) | null = null;

  beforeEach(() => {
    vi.clearAllMocks();
    FakeWebSocket.instances = [];
    (globalThis as unknown as { WebSocket: typeof WebSocket }).WebSocket =
      FakeWebSocket as unknown as typeof WebSocket;
    mocks.pathname = "/settings/general";
    mocks.search = "";
    mocks.selectedSessionId = null;
    mocks.sessionStatuses = {};
    mocks.listTaskSessions.mockResolvedValue([]);
    resetNotificationsForTest();
    resetBackgroundTasksForTest();
    resetAudioBriefTasksForTest();
    unregisterNav = registerWorkspaceNavigator(mocks.push);
  });

  afterEach(() => {
    vi.useRealTimers();
    unregisterNav?.();
    unregisterNav = null;
    cleanup();
    (globalThis as unknown as { WebSocket: typeof WebSocket }).WebSocket = origWebSocket;
  });

  function track(workspaceId: string, activeTurnId: string) {
    registerBackgroundTask({
      id: "shared", workspaceId, kind: "chat", label: "Question",
      href: "/chat/shared?dt_workspace=" + workspaceId, startedAt: Date.now(),
      meta: { activeTurnId },
    });
  }

  function summary(workspace: string, turn: string, status: string) {
    return {
      session_id: "shared", content_workspace_id: workspace, title: "Result " + workspace,
      status, latest_turn_id: turn,
      active_turn_id: ["running", "queued", "waiting_input"].includes(status) ? turn : "",
    };
  }

  it("isolates identical session and turn ids, including ownership and the return link", async () => {
    mocks.pathname = "/chat/shared";
    mocks.search = "dt_workspace=b";
    track("a", "t");
    track("b", "t");
    setLiveRuntimeTaskIds("live-b", liveSessionKeys("shared", { workspaceId: "b", activeTurnId: "t" }));
    mocks.listTaskSessions.mockResolvedValue([summary("b", "t", "cancelled"), summary("a", "t", "completed")]);
    const notice = vi.fn();
    const stop = subscribeNotifications(notice);
    render(<><BackgroundTaskMonitor /><ToastViewport /></>);
    fireEvent.click(await screen.findByRole("button", { name: "Return to view" }));
    await waitFor(() => expect(mocks.push).toHaveBeenCalledWith("/chat/shared?dt_workspace=a"));
    expect(getActiveBackgroundTasks().map((t) => t.workspaceId)).toEqual(["b"]);
    act(() => clearLiveRuntimeTaskIds("live-b"));
    await waitFor(() => expect(getActiveBackgroundTasks()).toHaveLength(0));
    expect(hasCompletedBackgroundTask("shared", "b")).toBe(false);
    expect(notice).toHaveBeenCalledTimes(1);
    stop();
  });

  it("resolves only the named turn when two turns share a session", async () => {
    vi.useFakeTimers();
    track("a", "one");
    track("a", "two");
    const notice = vi.fn();
    const stop = subscribeNotifications(notice);
    const legacy = { session_id: "shared", content_workspace_id: "a", status: "completed", active_turn_id: "" };
    mocks.listTaskSessions.mockResolvedValue([legacy]);
    await act(async () => { render(<BackgroundTaskMonitor />); });
    expect(notice).not.toHaveBeenCalled();
    expect(getActiveBackgroundTasks()).toHaveLength(2);
    mocks.listTaskSessions.mockResolvedValue([summary("a", "two", "completed")]);
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(getActiveBackgroundTasks().map((t) => t.meta?.activeTurnId)).toEqual(["one"]);
    expect(notice).toHaveBeenCalledTimes(1);
    mocks.listTaskSessions.mockResolvedValue([summary("a", "one", "cancelled")]);
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(getActiveBackgroundTasks()).toHaveLength(0);
    expect(notice).toHaveBeenCalledTimes(1);
    stop();
  });

  it("waits through queued, waiting_input and running and ignores a different turn", async () => {
    vi.useFakeTimers();
    track("a", "mine");
    const notice = vi.fn();
    const stop = subscribeNotifications(notice);
    mocks.listTaskSessions.mockResolvedValue([summary("a", "mine", "queued")]);
    await act(async () => { render(<BackgroundTaskMonitor />); });
    for (const row of [
      summary("a", "mine", "waiting_input"), summary("a", "mine", "running"),
      summary("a", "other", "completed"), summary("b", "mine", "failed"),
      summary("a", "mine", "idle"),
    ]) {
      mocks.listTaskSessions.mockResolvedValue([row]);
      await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
      expect(getActiveBackgroundTasks()).toHaveLength(1);
      expect(notice).not.toHaveBeenCalled();
    }
    mocks.listTaskSessions.mockResolvedValue([summary("a", "mine", "completed")]);
    await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
    expect(getActiveBackgroundTasks()).toHaveLength(0);
    expect(notice).toHaveBeenCalledTimes(1);
    expect(notice.mock.calls[0][0].tone).toBe("success");
    stop();
  });

  it.each(["failed", "rejected", "cancelled"])("handles %s after the sidebar drops ownership", async (status) => {
    mocks.sessionStatuses = { shared: { workspaceId: "a", activeTurnId: "mine", status: "running" } };
    const notice = vi.fn();
    const stop = subscribeNotifications(notice);
    const tree = () => <><WorkspaceSidebar /><BackgroundTaskMonitor /></>;
    const view = render(tree());
    await waitFor(() => expect(getActiveBackgroundTasks()).toHaveLength(1));
    mocks.sessionStatuses = {};
    view.rerender(tree());
    await act(async () => {});
    expect(notice).not.toHaveBeenCalled();
    expect(getActiveBackgroundTasks()).toHaveLength(1);
    mocks.listTaskSessions.mockResolvedValue([summary("a", "mine", status)]);
    view.rerender(tree());
    await waitFor(() => expect(getActiveBackgroundTasks()).toHaveLength(0));
    expect(notice).toHaveBeenCalledTimes(status === "cancelled" ? 0 : 1);
    if (status !== "cancelled") {
      expect(notice.mock.calls[0][0]).toMatchObject({ tone: "error", message: expect.stringMatching(/failed/) });
    }
    stop();
  });

  it("preserves readingWorkspaceId/readingMaterialId across STREAM_START -> BIND_SERVER_SESSION and resolves readingSessionRoute", () => {
    let st = reducer(initialState, { type: "NEW_SESSION", key: "draft_1", configuration: { workspaceMode: "immersive_reading", workspaceId: "ws-math" } });
    st = reducer(st, {
      type: "STREAM_START",
      key: "draft_1",
      startedAt: 1000,
      readingWorkspaceId: "rw-calculus",
      readingMaterialId: "mat-stewart",
    });
    expect(st.sessions.draft_1.readingWorkspaceId).toBe("rw-calculus");
    expect(st.sessions.draft_1.readingMaterialId).toBe("mat-stewart");

    st = reducer(st, {
      type: "BIND_SERVER_SESSION",
      key: "draft_1",
      sessionId: "sess-read-42",
      turnId: "turn-1",
    });
    expect(st.sessions["sess-read-42"].boundFromKey).toBe("draft_1");
    expect(st.sessions["sess-read-42"].readingWorkspaceId).toBe("rw-calculus");

    const href = resolveLiveSessionHref("sess-read-42", null, {
      workspaceMode: "immersive_reading",
      workspaceId: "ws-math",
      readingWorkspaceId: "rw-calculus",
      readingMaterialId: "mat-stewart",
    });
    expect(href).toContain("/learning/reading/rw-calculus/sessions/sess-read-42");
    expect(href).toContain("material=mat-stewart");
  });

  it("rekeys draft->sessionId and fires persistent completion toast across workspace unmount via BackgroundTaskMonitor", async () => {
    mountChatRuntime();
    registerBackgroundTask({
      id: "draft_9",
      kind: "reading",
      label: "Chain Rule Question",
      href: "/learning/reading/rw-1",
      workspaceId: "ws-1",
      startedAt: Date.now(),
      meta: {
        workspaceMode: "immersive_reading",
        readingWorkspaceId: "rw-1",
        readingMaterialId: "mat-1",
      },
    });
    // Simulate workspace switch / navigating to utility route: ChatRuntimeProvider unmounts
    unmountChatRuntime();
    mocks.listTaskSessions.mockResolvedValue([
      {
        id: "sess-rw-9",
        session_id: "sess-rw-9",
        title: "Chain Rule Answer",
        status: "completed",
        created_at: Math.floor(Date.now() / 1000),
        updated_at: Math.floor(Date.now() / 1000),
        message_count: 2,
        last_message: "Done",
        content_workspace_id: "ws-1",
        preferences: {
          workspace_mode: "immersive_reading",
          reading_workspace_id: "rw-1",
          reading_material_id: "mat-1",
        },
      },
    ]);

    render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    const toastText = await screen.findByText(/Chain Rule Answer/);
    expect(toastText).toBeInTheDocument();
    const returnBtn = screen.getByRole("button", { name: "Return to view" });
    fireEvent.click(returnBtn);
    await waitFor(() =>
      expect(mocks.push).toHaveBeenCalledWith(
        expect.stringContaining("/learning/reading/rw-1/sessions/sess-rw-9"),
      ),
    );
  });

  it("tracks detached knowledge indexing WebSocket when KnowledgePage is unmounted and notifies on completion", async () => {
    registerBackgroundTask({
      id: "kb:linear-algebra",
      kind: "knowledge",
      label: "Linear Algebra Textbook",
      href: "/knowledge-bases/linear-algebra",
      startedAt: Date.now(),
      meta: { kbName: "linear-algebra", wsTaskId: "kb_task_1" },
    });

    render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    expect(FakeWebSocket.instances[0].url).toContain("/ws/knowledge-bases/linear-algebra/progress");

    act(() => {
      FakeWebSocket.instances[0].emitProgress({
        task_id: "kb_task_1",
        stage: "completed",
      });
    });

    expect(await screen.findByText(/linear-algebra/)).toBeInTheDocument();
    expect(getActiveBackgroundTasks()).toHaveLength(0);
  });

  it("continues 3-minute audio brief TTS synthesis after modal closes and emits return notification", async () => {
    let resolveSynth!: (val: unknown) => void;
    mocks.generateAudioBrief.mockImplementation(
      () => new Promise((resolve) => { resolveSynth = resolve; }),
    );
    render(<ToastViewport />);

    const pending = startAudioBriefSynthesis(
      { mode: "daily_mistakes", material_id: "mat-7", language: "en" },
      {
        title: "Daily Review Brief",
        returnHref: "/learning/practice",
        onNavigate: (href) => mocks.push(href),
      },
    );
    expect(getActiveBackgroundTasks()).toHaveLength(1);

    await act(async () => {
      resolveSynth({
        brief_id: "b1",
        title: "Daily Review Brief",
        mode: "daily_mistakes",
        language: "en",
        item_count: 2,
        estimated_seconds: 120,
        audio_available: true,
        audio_url: "/api/voice/brief.wav",
        voice_tier: "kokoro",
        cached: false,
        segments: [],
      });
      await pending;
    });

    expect(await screen.findByText(/Daily Review Brief/)).toBeInTheDocument();
  });

  it("renders ReadingBackgroundTasksCapsule in reading header when tasks are active and hides at 0", () => {
    const { rerender } = render(<ReadingBackgroundTasksCapsule />);
    expect(screen.queryByTestId("reading-background-tasks-capsule")).toBeNull();

    act(() => {
      registerBackgroundTask({
        id: "chat-1",
        kind: "chat",
        label: "Derive Bayes Rule",
        href: "/chat/chat-1",
        startedAt: Date.now(),
      });
    });
    rerender(<ReadingBackgroundTasksCapsule />);
    const singleCapsule = screen.getByTestId("reading-background-tasks-capsule");
    expect(screen.getByRole("link", { name: "Derive Bayes Rule" })).toBe(singleCapsule);
    expect(singleCapsule).toHaveAttribute("aria-live", "polite");
    expect(singleCapsule).toHaveTextContent("Derive Bayes Rule");
    fireEvent.click(singleCapsule);
    expect(mocks.push).toHaveBeenCalledWith(expect.stringMatching(/^\/chat\/chat-1(\?|$)/));

    act(() => {
      registerBackgroundTask({
        id: "kb:physics",
        kind: "knowledge",
        label: "Physics Volume 1",
        href: "/knowledge-bases/physics",
        startedAt: Date.now() + 10,
      });
    });
    rerender(<ReadingBackgroundTasksCapsule />);
    const multiCapsule = screen.getByTestId("reading-background-tasks-capsule");
    expect(screen.getByRole("button", { name: "2 tasks running" })).toBe(multiCapsule);
    expect(multiCapsule).toHaveAttribute("aria-live", "polite");
    expect(multiCapsule).toHaveAttribute("aria-haspopup", "menu");
    expect(multiCapsule).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(multiCapsule);
    expect(multiCapsule).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("reading-background-tasks-menu")).toBeInTheDocument();

    act(() => {
      rekeyBackgroundTask("chat-1", "chat-1-bound");
    });
    expect(getActiveBackgroundTasks().some((t) => t.id === "chat-1-bound")).toBe(true);
  });

  it("resolves masterySessionRoute and tracks detached /ws/mastery-paths completion toast", async () => {
    const masteryHref = resolveLiveSessionHref("sess-m-7", null, {
      workspaceMode: "mastery_path",
      workspaceId: "ws-phys",
      masteryPathId: "path-mechanics",
    });
    expect(masteryHref).toContain("/learning/mastery/path-mechanics/sessions/sess-m-7");
    expect(masteryHref).toContain("dt_workspace=ws-phys");

    registerBackgroundTask({
      id: "mastery-ws:path-mechanics",
      kind: "mastery",
      label: "Classical Mechanics",
      href: "/learning/mastery/path-mechanics?dt_workspace=ws-phys",
      workspaceId: "ws-phys",
      startedAt: Date.now(),
      meta: { masteryPathId: "path-mechanics" },
    });

    render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    expect(FakeWebSocket.instances[0].url).toContain("/ws/mastery-paths");

    act(() => {
      FakeWebSocket.instances[0].emitProgress({
        type: "topic_event",
        path_id: "path-mechanics",
        revision: 3,
        reason: "outline_ready",
        sequence: 1,
        events: [],
      });
    });

    expect(await screen.findByText(/Classical Mechanics/)).toBeInTheDocument();
    expect(getActiveBackgroundTasks()).toHaveLength(0);
  });

  it("polls ws-a detached task after ws-a -> ws-b switch even while isChatRuntimeMounted() stays true", async () => {
    mocks.pathname = "/chat";
    mountChatRuntime();
    registerBackgroundTask({
      id: "draft_ws_a",
      kind: "reading",
      label: "WS A Reading Question",
      href: "/learning/reading/rw-a?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: Date.now(),
      meta: {
        workspaceMode: "immersive_reading",
        readingWorkspaceId: "rw-a",
        readingMaterialId: "mat-a",
      },
    });
    setLiveOwnedSessionIds(["draft_ws_a"]);

    mocks.listTaskSessions.mockResolvedValue([
      {
        id: "sess-ws-a",
        session_id: "sess-ws-a",
        title: "WS A Reading Answer",
        status: "completed",
        created_at: Math.floor(Date.now() / 1000),
        updated_at: Math.floor(Date.now() / 1000),
        message_count: 2,
        last_message: "Done",
        content_workspace_id: "ws-a",
        preferences: {
          workspace_mode: "immersive_reading",
          reading_workspace_id: "rw-a",
          reading_material_id: "mat-a",
        },
      },
    ]);

    render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    expect(isChatRuntimeMounted()).toBe(true);
    expect(mocks.listTaskSessions).not.toHaveBeenCalled();

    // Simulate WorkspaceRuntimeBoundary switching ws-a -> ws-b synchronously
    act(() => {
      setLiveOwnedSessionIds([]);
      unmountChatRuntime();
      mountChatRuntime();
    });
    expect(isChatRuntimeMounted()).toBe(true);

    await waitFor(() => expect(mocks.listTaskSessions).toHaveBeenCalled());
    expect(await screen.findByText(/WS A Reading Answer/)).toBeInTheDocument();
    const returnBtn = screen.getByRole("button", { name: "Return to view" });
    fireEvent.click(returnBtn);
    await waitFor(() =>
      expect(mocks.push).toHaveBeenCalledWith(
        expect.stringContaining("/learning/reading/rw-a/sessions/sess-ws-a"),
      ),
    );
  });

  it("enforces strict workspaceMode and workspaceId in matchesDraftToSession", async () => {
    registerBackgroundTask({
      id: "draft_plain",
      kind: "chat",
      label: "Plain Chat Draft",
      href: "/chat?dt_workspace=ws-1",
      workspaceId: "ws-1",
      startedAt: Date.now(),
      meta: { workspaceMode: null },
    });

    const nowSec = Math.floor(Date.now() / 1000);
    mocks.listTaskSessions.mockResolvedValue([
      {
        id: "sess-reading",
        session_id: "sess-reading",
        title: "Reading Session",
        status: "completed",
        created_at: nowSec,
        updated_at: nowSec,
        message_count: 2,
        last_message: "Done",
        content_workspace_id: "ws-1",
        preferences: { workspace_mode: "immersive_reading", reading_workspace_id: "rw-1" },
      },
      {
        id: "sess-mastery",
        session_id: "sess-mastery",
        title: "Mastery Session",
        status: "completed",
        created_at: nowSec,
        updated_at: nowSec,
        message_count: 2,
        last_message: "Done",
        content_workspace_id: "ws-1",
        preferences: { workspace_mode: "mastery_path", mastery_path_id: "path-1" },
      },
      {
        id: "sess-ws2",
        session_id: "sess-ws2",
        title: "Wrong Workspace Session",
        status: "completed",
        created_at: nowSec,
        updated_at: nowSec,
        message_count: 2,
        last_message: "Done",
        content_workspace_id: "ws-2",
        preferences: { workspace_mode: "" },
      },
    ]);

    render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    await waitFor(() => expect(mocks.listTaskSessions).toHaveBeenCalled());
    await act(async () => {
      await Promise.resolve();
    });

    expect(getActiveBackgroundTasks().map((t) => t.id)).toEqual(["draft_plain"]);
    expect(screen.queryByRole("button", { name: "Return to view" })).toBeNull();
  });

  it("deduplicates duplicate completeBackgroundTask calls and re-notifies on fresh turns", () => {
    render(<ToastViewport />);

    act(() => {
      registerBackgroundTask({
        id: "sess_dup",
        kind: "chat",
        label: "Turn 1",
        href: "/chat/sess_dup",
        startedAt: 1000,
        meta: { activeTurnId: "turn-42" },
      });
    });

    let firstId = 0;
    let dupId = 0;
    act(() => {
      firstId = completeBackgroundTask("sess_dup", {
        status: "completed",
        label: "Turn 1",
        href: "/chat/sess_dup",
        message: "Turn 1 complete",
        actionLabel: "Return to view",
        onNavigate: mocks.push,
      });
      dupId = completeBackgroundTask("sess_dup", {
        status: "completed",
        label: "Turn 1",
        href: "/chat/sess_dup",
        message: "Turn 1 complete",
        actionLabel: "Return to view",
        onNavigate: mocks.push,
      });
    });
    expect(firstId).toBeGreaterThan(0);
    expect(dupId).toBe(0);
    expect(screen.queryByText(/Repeated/i)).toBeNull();

    // Fresh turn with activeTurnId
    let turn2Id = 0;
    act(() => {
      registerBackgroundTask({
        id: "sess_dup",
        kind: "chat",
        label: "Turn 2",
        href: "/chat/sess_dup",
        startedAt: 1000,
        meta: { activeTurnId: "turn-43" },
      });
      turn2Id = completeBackgroundTask("sess_dup", {
        status: "completed",
        label: "Turn 2",
        href: "/chat/sess_dup",
        message: "Turn 2 complete",
      });
    });
    expect(turn2Id).toBeGreaterThan(0);

    // Fresh turn WITHOUT activeTurnId in the same millisecond
    let turn3Id = 0;
    let turn3DupId = 0;
    act(() => {
      registerBackgroundTask({
        id: "sess_dup",
        kind: "chat",
        label: "Turn 3",
        href: "/chat/sess_dup",
        startedAt: 1000,
      });
      turn3Id = completeBackgroundTask("sess_dup", {
        status: "completed",
        label: "Turn 3",
        href: "/chat/sess_dup",
        message: "Turn 3 complete",
      });
      turn3DupId = completeBackgroundTask("sess_dup", {
        status: "completed",
        label: "Turn 3",
        href: "/chat/sess_dup",
        message: "Turn 3 complete",
      });
    });
    expect(turn3Id).toBeGreaterThan(0);
    expect(turn3DupId).toBe(0);
  });

  it("gates audio brief completion toast on audio_available && audio_url and routes fallback to error notice", async () => {
    mocks.generateAudioBrief.mockResolvedValue({
      brief_id: "b-fallback",
      title: "Fallback Brief",
      mode: "daily_mistakes",
      language: "en",
      item_count: 1,
      estimated_seconds: 60,
      audio_available: false,
      audio_url: "",
      voice_tier: "browser_web_speech",
      cached: false,
      segments: [],
    });

    render(<ToastViewport />);

    await act(async () => {
      await startAudioBriefSynthesis(
        { mode: "daily_mistakes", material_id: "mat-fallback", language: "en" },
        {
          title: "Fallback Brief",
          returnHref: "/learning/practice",
          onNavigate: (href) => mocks.push(href),
        },
      );
    });

    expect(screen.queryByText(/is ready/i)).toBeNull();
    expect(await screen.findByText(/could not finish/i)).toBeInTheDocument();
    expect(getActiveBackgroundTasks()).toHaveLength(0);

    // When modal is open, zero toast is emitted
    cleanup();
    resetNotificationsForTest();
    render(<ToastViewport />);
    const payload = { mode: "daily_mistakes" as const, material_id: "mat-open", language: "en" as const };
    const key = audioBriefCacheKey(payload);
    markAudioBriefModalOpen(key, true);
    try {
      await act(async () => {
        await startAudioBriefSynthesis(payload, {
          title: "Open Modal Brief",
          returnHref: "/learning/practice",
        });
      });
      expect(screen.queryByText(/could not finish/i)).toBeNull();
      expect(screen.queryByText(/is ready/i)).toBeNull();
      expect(getActiveBackgroundTasks()).toHaveLength(0);
    } finally {
      markAudioBriefModalOpen(key, false);
    }
  });

  it("uses studio.taskReadingFallbackTitle in WorkspaceSidebar for untitled reading sessions", async () => {
    mocks.pathname = "/learning/practice";
    mocks.selectedSessionId = null;
    mocks.sessionStatuses = {
      "sess-read-untitled": {
        status: "running",
        activeTurnId: "t-r1",
        workspaceMode: "immersive_reading",
        workspaceId: "ws-1",
        readingWorkspaceId: "rw-1",
      },
    };
    mocks.listTaskSessions.mockResolvedValue([]);

    const { rerender } = render(
      <>
        <WorkspaceSidebar />
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );
    await waitFor(() => expect(getActiveBackgroundTasks()).toHaveLength(1));

    mocks.listTaskSessions.mockResolvedValue([{
      session_id: "sess-read-untitled", content_workspace_id: "ws-1", title: "",
      status: "completed", latest_turn_id: "t-r1",
      preferences: { workspace_mode: "immersive_reading", reading_workspace_id: "rw-1" },
    }]);
    mocks.sessionStatuses = {};
    rerender(
      <>
        <WorkspaceSidebar />
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    expect(await screen.findByText(/Reading conversation/)).toBeInTheDocument();
    expect(screen.queryByText(/Background task/)).toBeNull();
  });

  it("isolates per-owner live runtime task ownership on ws-a -> ws-b switch even when ws-b owns a different task", async () => {
    mocks.pathname = "/chat";
    const now = Date.now();
    registerBackgroundTask({
      id: "draft_ws_a_owned",
      kind: "chat",
      label: "WS A Draft",
      href: "/chat?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: now,
      meta: { workspaceMode: null },
    });

    setLiveRuntimeTaskIds("runtime-ws-a", ["draft_ws_a_owned"]);
    mocks.listTaskSessions.mockResolvedValue([
      {
        id: "sess-ws-a-done",
        session_id: "sess-ws-a-done",
        title: "WS A Completed Reply",
        status: "completed",
        created_at: Math.floor(now / 1000),
        updated_at: Math.floor(now / 1000),
        message_count: 2,
        last_message: "Done",
        content_workspace_id: "ws-a",
        preferences: { workspace_mode: "" },
      },
    ]);

    render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );
    expect(mocks.listTaskSessions).not.toHaveBeenCalled();

    // ws-a unmounts and ws-b mounts with its own live task
    act(() => {
      clearLiveRuntimeTaskIds("runtime-ws-a");
      registerBackgroundTask({
        id: "sess-ws-b-live",
        kind: "chat",
        label: "WS B Live",
        href: "/chat/sess-ws-b-live?dt_workspace=ws-b",
        workspaceId: "ws-b",
        startedAt: now,
        meta: { workspaceMode: null },
      });
      setLiveRuntimeTaskIds("runtime-ws-b", ["sess-ws-b-live"]);
    });

    await waitFor(() => expect(mocks.listTaskSessions).toHaveBeenCalled());
    expect(await screen.findByText(/WS A Completed Reply/)).toBeInTheDocument();
    // ws-b's live task remains untouched and is not falsely polled/completed
    expect(getActiveBackgroundTasks().map((t) => t.id)).toEqual(["sess-ws-b-live"]);
  });

  it("does not bind a fresh draft_* task to an unrelated session completed 2s before task.startedAt", async () => {
    const now = Date.now();
    registerBackgroundTask({
      id: "draft_brand_new",
      kind: "chat",
      label: "Brand New Draft",
      href: "/chat?dt_workspace=ws-1",
      workspaceId: "ws-1",
      startedAt: now,
      meta: { workspaceMode: null },
    });

    mocks.listTaskSessions.mockResolvedValue([
      {
        id: "sess-prior-completed",
        session_id: "sess-prior-completed",
        title: "Old Completed Session",
        status: "completed",
        created_at: (now - 60_000) / 1000,
        updated_at: (now - 2_000) / 1000,
        message_count: 4,
        last_message: "Old answer",
        content_workspace_id: "ws-1",
        preferences: { workspace_mode: "" },
      },
      {
        id: "sess-prior-idle",
        session_id: "sess-prior-idle",
        title: "Old Idle Session",
        status: "idle",
        created_at: (now - 500) / 1000,
        updated_at: (now - 500) / 1000,
        message_count: 2,
        last_message: "Idle",
        content_workspace_id: "ws-1",
        preferences: { workspace_mode: "" },
      },
    ]);

    render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    await waitFor(() => expect(mocks.listTaskSessions).toHaveBeenCalled());
    await act(async () => {
      await Promise.resolve();
    });

    expect(getActiveBackgroundTasks().map((t) => t.id)).toEqual(["draft_brand_new"]);
    expect(screen.queryByText(/Old Completed Session/)).toBeNull();
    expect(screen.queryByText(/Old Idle Session/)).toBeNull();
  });

  it("suppresses and auto-dismisses completion toast when decoded CJK pathname matches percent-encoded href", async () => {
    mocks.pathname = "/knowledge-bases/高中数学";
    registerBackgroundTask({
      id: "kb:高中数学",
      kind: "knowledge",
      label: "高中数学",
      href: "/knowledge-bases/%E9%AB%98%E4%B8%AD%E6%95%B0%E5%AD%A6",
      startedAt: Date.now(),
      meta: { kbName: "高中数学", wsTaskId: "kb_cjk_1" },
    });

    const view = render(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    act(() => {
      FakeWebSocket.instances[0].emitProgress({
        task_id: "kb_cjk_1",
        stage: "completed",
      });
    });

    // User is actively viewing /knowledge-bases/高中数学 -> suppress toast
    expect(getActiveBackgroundTasks()).toHaveLength(0);
    expect(screen.queryByText(/高中数学.*indexed/i)).toBeNull();

    // Now test auto-dismiss when task completes while elsewhere, then user navigates to CJK path
    mocks.pathname = "/settings/general";
    view.rerender(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );
    act(() => {
      registerBackgroundTask({
        id: "kb:高中数学-2",
        kind: "knowledge",
        label: "高中数学",
        href: "/knowledge-bases/%E9%AB%98%E4%B8%AD%E6%95%B0%E5%AD%A6",
        startedAt: Date.now(),
        meta: { kbName: "高中数学", wsTaskId: "kb_cjk_2" },
      });
    });
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(2));
    act(() => {
      FakeWebSocket.instances[1].emitProgress({
        task_id: "kb_cjk_2",
        stage: "completed",
      });
    });
    expect(await screen.findByText(/高中数学/)).toBeInTheDocument();

    // Navigate back to decoded CJK pathname -> toast auto-dismisses
    mocks.pathname = "/knowledge-bases/高中数学";
    view.rerender(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );
    await waitFor(() => expect(screen.queryByText(/indexed and ready/i)).toBeNull());
  });

  it("drops stale draft_* without emitting a phantom toast when matched session already completed while viewed", async () => {
    const now = Date.now();
    mocks.pathname = "/chat/sess-a1";
    mocks.selectedSessionId = "sess-a1";
    mocks.sessionStatuses = {
      "sess-a1": {
        status: "running",
        activeTurnId: "turn-a1",
        workspaceMode: null,
        workspaceId: "ws-a",
      },
    };
    mocks.listTaskSessions.mockResolvedValue([]);

    registerBackgroundTask({
      id: "draft_a1",
      kind: "chat",
      label: "Draft Question A1",
      href: "/chat?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: now,
      meta: { workspaceMode: null },
    });

    const view = render(
      <>
        <WorkspaceSidebar />
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );
    await waitFor(() => expect(getActiveBackgroundTasks().some((t) => t.id === "sess-a1")).toBe(true));

    // Session finishes while the user is actively viewing /chat/sess-a1
    mocks.search = "dt_workspace=ws-a";
    mocks.listTaskSessions.mockResolvedValue([{
      session_id: "sess-a1", content_workspace_id: "ws-a", status: "completed",
      latest_turn_id: "turn-a1", title: "Session A1 Title",
      created_at: now / 1000, updated_at: now / 1000,
    }]);
    mocks.sessionStatuses = {};
    view.rerender(
      <>
        <WorkspaceSidebar />
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );
    await waitFor(() => expect(hasCompletedBackgroundTask("sess-a1")).toBe(true));
    expect(screen.queryByRole("button", { name: "Return to view" })).toBeNull();

    // User switches away to /learning -> orphaned draft_a1 must be removed cleanly without phantom toast
    mocks.pathname = "/learning";
    mocks.selectedSessionId = null;
    mocks.listTaskSessions.mockResolvedValue([
      {
        id: "sess-a1",
        session_id: "sess-a1",
        title: "Session A1 Title",
        status: "completed",
        created_at: Math.floor(now / 1000),
        updated_at: Math.floor(now / 1000),
        message_count: 2,
        last_message: "Done",
        content_workspace_id: "ws-a",
        preferences: { workspace_mode: "" },
      },
    ]);
    view.rerender(
      <>
        <BackgroundTaskMonitor />
        <ToastViewport />
      </>,
    );

    await waitFor(() => expect(mocks.listTaskSessions).toHaveBeenCalled());
    await waitFor(() => expect(getActiveBackgroundTasks()).toHaveLength(0));
    expect(screen.queryByText(/Session A1 Title/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Return to view" })).toBeNull();
    expect(hasCompletedBackgroundTask("sess-a1")).toBe(true);

    // Direct rekeyBackgroundTask guard also refuses to resurrect a completed session
    act(() => {
      registerBackgroundTask({
        id: "draft_a2",
        kind: "chat",
        label: "Stale Draft 2",
        href: "/chat?dt_workspace=ws-a",
        workspaceId: "ws-a",
        startedAt: now,
        meta: { workspaceMode: null },
      });
      rekeyBackgroundTask("draft_a2", "sess-a1");
    });
    expect(getActiveBackgroundTasks()).toHaveLength(0);
    expect(hasCompletedBackgroundTask("sess-a1")).toBe(true);
  });

  it("prefers uncompleted sess-a2 over completed sess-a1 under a same-second updated_at tie and preserves draft_a2 before sess-a2 appears", async () => {
    const now = Date.now();
    const nowSec = Math.floor(now / 1000);
    mocks.pathname = "/chat/sess-a1";
    mocks.selectedSessionId = "sess-a1";

    // Step 1: sess-a1 runs and completes while viewed (so hasCompletedBackgroundTask("sess-a1") === true)
    registerBackgroundTask({
      id: "sess-a1",
      kind: "chat",
      label: "First Viewed Chat",
      href: "/chat/sess-a1?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: now,
      meta: { workspaceMode: null },
    });
    completeBackgroundTask("sess-a1", {
      status: "completed",
      label: "First Viewed Chat",
      href: "/chat/sess-a1?dt_workspace=ws-a",
      message: "Completed First Viewed Chat",
      actionLabel: "Return to view",
      isViewing: true,
    });
    expect(hasCompletedBackgroundTask("sess-a1")).toBe(true);

    // Step 2: User starts a genuine new draft_a2 in ws-a (without knownSessionIds) and navigates away
    mocks.pathname = "/learning";
    mocks.selectedSessionId = null;
    registerBackgroundTask({
      id: "draft_a2",
      kind: "chat",
      label: "Draft Question A2",
      href: "/chat?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: now,
      meta: { workspaceMode: null },
    });

    // Poll 1: sess-a2 has not appeared yet, only completed sess-a1 is listed -> must NOT drop draft_a2
    mocks.listTaskSessions.mockResolvedValueOnce([
      {
        id: "sess-a1",
        session_id: "sess-a1",
        title: "First Viewed Chat",
        status: "completed",
        created_at: nowSec,
        updated_at: nowSec,
        message_count: 2,
        last_message: "Done 1",
        content_workspace_id: "ws-a",
        preferences: { workspace_mode: "" },
      },
    ]);

    vi.useFakeTimers();
    try {
      render(
        <>
          <BackgroundTaskMonitor />
          <ToastViewport />
        </>,
      );

      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(mocks.listTaskSessions).toHaveBeenCalledTimes(1);
      expect(getActiveBackgroundTasks().map((t) => t.id)).toEqual(["draft_a2"]);
      expect(screen.queryByText(/First Viewed Chat/)).toBeNull();

      // Poll 2: sess-a1 and sess-a2 tie on the exact same second updated_at, with sess-a1 first
      mocks.listTaskSessions.mockResolvedValue([
        {
          id: "sess-a1",
          session_id: "sess-a1",
          title: "First Viewed Chat",
          status: "completed",
          created_at: nowSec,
          updated_at: nowSec,
          message_count: 2,
          last_message: "Done 1",
          content_workspace_id: "ws-a",
          preferences: { workspace_mode: "" },
        },
        {
          id: "sess-a2",
          session_id: "sess-a2",
          title: "Second Genuine Chat",
          status: "completed",
          created_at: nowSec,
          updated_at: nowSec,
          message_count: 2,
          last_message: "Done 2",
          content_workspace_id: "ws-a",
          preferences: { workspace_mode: "" },
        },
      ]);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(3100);
        await Promise.resolve();
        await Promise.resolve();
      });
    } finally {
      vi.useRealTimers();
    }

    expect(screen.getByText(/Second Genuine Chat/)).toBeInTheDocument();
    expect(screen.queryByText(/First Viewed Chat/)).toBeNull();
    expect(getActiveBackgroundTasks()).toHaveLength(0);
  });

  it("preserves genuine draft_a2 when an unrelated session sess-a1 completes Turn 2 before sess-a2 appears", async () => {
    const now = Date.now();
    const nowSec = Math.floor(now / 1000);
    mocks.pathname = "/chat/sess-a1";
    mocks.selectedSessionId = "sess-a1";

    // Step 1: sess-a1 runs Turn 1 and completes while viewed (records initial session seq)
    registerBackgroundTask({
      id: "sess-a1",
      kind: "chat",
      label: "Session A1 Turn 1",
      href: "/chat/sess-a1?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: now,
      meta: { workspaceMode: null },
    });
    completeBackgroundTask("sess-a1", {
      status: "completed",
      label: "Session A1 Turn 1",
      href: "/chat/sess-a1?dt_workspace=ws-a",
      message: "Completed Session A1 Turn 1",
      actionLabel: "Return to view",
      isViewing: true,
    });
    expect(hasCompletedBackgroundTask("sess-a1")).toBe(true);

    // Step 2: User starts genuine new draft_a2 (without knownSessionIds)
    registerBackgroundTask({
      id: "draft_a2",
      kind: "chat",
      label: "Draft Question A2",
      href: "/chat?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: now,
      meta: { workspaceMode: null },
    });

    // Step 3: Interleaved Turn 2 on sess-a1 starts and completes before sess-a2 appears
    registerBackgroundTask({
      id: "sess-a1",
      kind: "chat",
      label: "Session A1 Turn 2",
      href: "/chat/sess-a1?dt_workspace=ws-a",
      workspaceId: "ws-a",
      startedAt: now,
      meta: { workspaceMode: null },
    });
    completeBackgroundTask("sess-a1", {
      status: "completed",
      label: "Session A1 Turn 2",
      href: "/chat/sess-a1?dt_workspace=ws-a",
      message: "Completed Session A1 Turn 2",
      actionLabel: "Return to view",
      isViewing: true,
    });

    // Step 4: User navigates away while draft_a2 is still binding
    mocks.pathname = "/learning";
    mocks.selectedSessionId = null;

    // Poll 1: Only sess-a1 (completed) is returned -> must NOT drop draft_a2
    mocks.listTaskSessions.mockResolvedValueOnce([
      {
        id: "sess-a1",
        session_id: "sess-a1",
        title: "Session A1 Turn 2",
        status: "completed",
        created_at: nowSec,
        updated_at: nowSec,
        message_count: 4,
        last_message: "Done Turn 2",
        content_workspace_id: "ws-a",
        preferences: { workspace_mode: "" },
      },
    ]);

    vi.useFakeTimers();
    try {
      render(
        <>
          <BackgroundTaskMonitor />
          <ToastViewport />
        </>,
      );

      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(mocks.listTaskSessions).toHaveBeenCalledTimes(1);
      expect(getActiveBackgroundTasks().map((t) => t.id)).toEqual(["draft_a2"]);
      expect(screen.queryByText(/Session A1 Turn 2/)).toBeNull();

      // Poll 2: sess-a2 appears and completes -> emits sess-a2 toast
      mocks.listTaskSessions.mockResolvedValue([
        {
          id: "sess-a1",
          session_id: "sess-a1",
          title: "Session A1 Turn 2",
          status: "completed",
          created_at: nowSec,
          updated_at: nowSec,
          message_count: 4,
          last_message: "Done Turn 2",
          content_workspace_id: "ws-a",
          preferences: { workspace_mode: "" },
        },
        {
          id: "sess-a2",
          session_id: "sess-a2",
          title: "Second Genuine Chat",
          status: "completed",
          created_at: nowSec,
          updated_at: nowSec,
          message_count: 2,
          last_message: "Done A2",
          content_workspace_id: "ws-a",
          preferences: { workspace_mode: "" },
        },
      ]);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(3100);
        await Promise.resolve();
        await Promise.resolve();
      });
    } finally {
      vi.useRealTimers();
    }

    expect(screen.getByText(/Second Genuine Chat/)).toBeInTheDocument();
    expect(screen.queryByText(/Session A1 Turn 2/)).toBeNull();
    expect(getActiveBackgroundTasks()).toHaveLength(0);
  });
});
