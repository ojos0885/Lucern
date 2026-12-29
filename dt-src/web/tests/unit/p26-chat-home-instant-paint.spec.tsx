import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { initI18n } from "@/i18n/init";
import type { ChatState } from "@/features/chat/ChatStateAdapter";
import { invalidateLLMOptionsCache, listLLMOptions } from "@/lib/llm-options";
import { localProfile } from "../fixtures/resolved-local-profile";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { writePrincipalLocal } from "@/lib/principal-storage";
import { useLLMOptions } from "@/hooks/useLLMOptions";

initI18n("en");

const fixture = vi.hoisted(() => ({
  adapter: {
    state: null as unknown as ChatState,
    setTools: vi.fn(),
    setCapability: vi.fn(),
    configureSession: vi.fn(),
    setKBs: vi.fn(),
    setLLMSelection: vi.fn(),
    setPersonaSelection: vi.fn(),
    setAnswerBy: vi.fn(),
    setResourceSelection: vi.fn(),
    setCreateTarget: vi.fn(),
    setReplyLanguageOverride: vi.fn(() => Promise.resolve()),
    sendMessage: vi.fn(),
    queueMessage: vi.fn(),
    withdrawQueuedMessage: vi.fn(),
    cancelStreamingTurn: vi.fn(),
    reconnectStream: vi.fn(),
    abandonAndResendStream: vi.fn(),
    submitUserReply: vi.fn(async () => true),
    regenerateLastMessage: vi.fn(),
    resendLastMessage: vi.fn(),
    deleteTurn: vi.fn(async () => ({
      detachedThreadIds: [] as string[],
      deletedMessageIds: [] as number[],
    })),
    discardFailedSubmission: vi.fn(),
    retryFailedSubmission: vi.fn(),
    editMessage: vi.fn(),
    switchBranch: vi.fn(),
    newSession: vi.fn(() => "draft:general"),
    loadSession: vi.fn(async () => []),
    showCachedSession: vi.fn(() => false),
    loadMessageTrace: vi.fn(async () => undefined),
    releaseMessageTrace: vi.fn(),
    setCourseId: vi.fn(),
  },
  deferLlmOptions: true,
  setOnboarding: vi.fn(),
  isServerRender: false,
  apiFetch: vi.fn(),
  viewer: {
    openFileTab: vi.fn(),
    openWebTab: vi.fn(),
    openMarkdownNoteTab: vi.fn(),
    openQuizFollowupTab: vi.fn(),
    openSideChatTab: vi.fn(),
    openSideChatThread: vi.fn(),
    closeSideChatThread: vi.fn(),
    clearSideChatSource: vi.fn(),
    openGeogebraTab: vi.fn(),
    openSubagentTab: vi.fn(),
    focusActivityHome: vi.fn(),
  },
}));

vi.mock("react-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-dom")>();
  return {
    ...actual,
    createPortal: (
      node: ReactNode,
      container: Element | DocumentFragment,
      key?: string | null,
    ) => {
      // Simulate Node SSR where `typeof document === "undefined"` guards skip portals.
      if (fixture.isServerRender) return null;
      return actual.createPortal(node, container, key);
    },
  };
});

vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => path,
  apiFetch: (...args: unknown[]) => fixture.apiFetch(...args),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => fixture.adapter,
}));

vi.mock("@/features/chat/controllers/useChatRouteSession", () => ({
  useChatRouteSession: () => ({
    sessionId: null,
    router: { push: vi.fn(), replace: vi.fn() },
  }),
}));

vi.mock("next/navigation", async (importOriginal) => {
  const actual = await importOriginal<typeof import("next/navigation")>();
  return {
    ...actual,
    useSearchParams: () => new URLSearchParams(""),
    useRouter: () => ({
      push: vi.fn(),
      replace: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      prefetch: vi.fn(),
      refresh: vi.fn(),
    }),
    usePathname: () => "/chat",
  };
});

vi.mock("@/components/chat/home/LazySessionViewerPanel", async () => {
  const { forwardRef, useImperativeHandle } = await import("react");
  return {
    default: forwardRef(function StubViewer(_props: unknown, ref) {
      useImperativeHandle(ref, () => fixture.viewer, []);
      return null;
    }),
  };
});

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityCatalog: () => ({
    capabilities: [
      {
        value: "",
        label: "Chat",
        description: "",
        allowedTools: ["web_search", "reason"],
        defaultTools: [],
      },
    ],
    visibleCapabilities: [
      { value: "", label: "Chat", description: "", allowedTools: [] },
    ],
    isLoading: false,
    error: null,
  }),
}));

vi.mock("@/context/AppShellContext", () => ({
  useAppShell: () => ({
    setActiveSessionId: vi.fn(),
    setFullscreenOnboarding: fixture.setOnboarding,
    language: "en",
  }),
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: "" }),
}));

vi.mock("@/hooks/useWorkspaceBinding", () => ({
  useWorkspaceBinding: () => ({
    selectWorkspace: vi.fn(),
    error: "",
    pending: false,
  }),
}));

vi.mock("@/hooks/useComposerResources", () => ({
  useComposerResources: () => ({ skills: [], mcp: [] }),
}));

vi.mock("@/hooks/useSessionThreads", () => ({
  useSessionThreads: () => ({ threads: [], byMessageId: new Map(), refresh: vi.fn() }),
}));

vi.mock("@/lib/session-api", () => ({
  listSessions: vi.fn(async () => []),
  fetchSessionAskHint: vi.fn(async () => ""),
  updateSessionOrganization: vi.fn(async () => ({})),
  getSessionOrganization: vi.fn(async (sessionId: string) => ({
    session_id: sessionId,
    title: "",
    preferences: {},
  })),
  deleteSession: vi.fn(async () => undefined),
  listSessionThreads: vi.fn(async () => []),
}));

vi.mock("@/features/knowledge/api/catalog", () => ({
  listKnowledgeBases: vi.fn(async () => []),
}));

vi.mock("@/lib/tools-settings", () => ({
  getEnabledOptionalTools: vi.fn(async () => []),
  invalidateEnabledOptionalToolsCache: vi.fn(),
}));

vi.mock("@/lib/courses-api", () => ({
  listCourses: vi.fn(async () => []),
}));

vi.mock("@/features/pedagogy/transport/guidance-policy-api", () => ({
  getGuidancePolicy: vi.fn(async () => null),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

const { default: ChatWorkspace } = await import(
  "@/features/chat/components/ChatWorkspace"
);

function emptyChatState(): ChatState {
  return {
    sessionKey: "draft:general",
    courseId: "",
    sessionId: null,
    sessionTitle: "",
    enabledTools: [],
    activeCapability: "",
    workspaceMode: null,
    knowledgeBases: [],
    llmSelection: null,
    masteryPathId: null,
    masterySessionMode: null,
    noteDocumentId: null,
    createTarget: null,
    workspaceId: null,
    personaSelection: "",
    answerBy: null,
    resourceSelection: { skills: [], mcp: [] },
    messages: [],
    isStreaming: false,
    currentStage: "",
    language: "en",
    replyLanguageOverride: null,
    selectedBranches: {},
    lastTurnFailed: false,
    submissionFailed: false,
    submissionNeedsReview: false,
    submissionNotSaved: false,
    queuedMessages: [],
  };
}

function makeResponse(payload: unknown): Response {
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("P2.6 /chat instant home paint & beige/capsule removal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    updateRecoveryPrincipal(localProfile);
    invalidateLLMOptionsCache();
    fixture.deferLlmOptions = true;
    fixture.isServerRender = false;
    fixture.adapter.state = emptyChatState();
    fixture.apiFetch.mockImplementation(async (input: unknown) => {
      const url = String(input ?? "");
      if (url.includes("/api/settings/llm-options")) {
        if (fixture.deferLlmOptions) {
          return new Promise<Response>(() => {});
        }
        return makeResponse({ active: null, options: [] });
      }
      if (url.includes("/api/dashboard/suggestions")) {
        return makeResponse({
          suggestions: [],
          stale: false,
          status: "no-material",
        });
      }
      if (url.includes("/api/settings")) {
        return makeResponse({ ui: {} });
      }
      return makeResponse({});
    });
  });

  afterEach(() => {
    invalidateLLMOptionsCache();
  });

  it("renders textarea and real ScopeSelector immediately while llmOptionsLoading=true and llmOptions=[] with 0 beige bands or empty capsule", async () => {
    const view = render(<ChatWorkspace />);

    // Immediate first paint: composer textarea and ScopeSelector radio buttons exist synchronously.
    const textarea = view.container.querySelector("textarea");
    expect(textarea).toBeInTheDocument();

    const scopeGroup = screen.getByRole("radiogroup", { name: "Search scope" });
    expect(scopeGroup).toBeInTheDocument();
    expect(
      within(scopeGroup).getByRole("radio", { name: "This book" }),
    ).toBeInTheDocument();
    expect(
      within(scopeGroup).getByRole("radio", { name: "Web allowed" }),
    ).toBeInTheDocument();

    // Minimal home heading & StarterSuggestions are visible immediately (no chatHomeResolving gate).
    expect(
      screen.getByRole("heading", { level: 1, name: "Start with a book" }),
    ).toBeInTheDocument();
    expect(view.container.querySelector(".dt-starters")).toBeInTheDocument();
    expect(fixture.setOnboarding).toHaveBeenLastCalledWith(null);
    // The static actions must paint immediately. Do not start a background read
    // that an empty model catalog will cancel when the first-run wizard mounts.
    expect(fixture.apiFetch.mock.calls.some(([url]) =>
      String(url).includes("/api/dashboard/suggestions"),
    )).toBe(false);
    expect(
      view.container.querySelector('[aria-busy="true"] .h-\\[44px\\].w-48'),
    ).toBeNull();

    // Zero QueuedMessages beige placeholder bands and zero empty ScopeSelector skeleton pills.
    expect(
      view.container.querySelector(
        "div.h-\\[36px\\].rounded-xl.bg-\\[var\\(--secondary\\)\\]",
      ),
    ).toBeNull();
    expect(
      view.container.querySelector(
        "span.h-\\[36px\\].w-24.rounded-full.border",
      ),
    ).toBeNull();
    expect(screen.queryByRole("list", { name: "Queued messages" })).toBeNull();

    view.unmount();
  });

  it("renders QueuedMessages only when queuedMessages is non-empty", async () => {
    const view = render(<ChatWorkspace />);
    expect(screen.queryByRole("list", { name: "Queued messages" })).toBeNull();

    fixture.adapter.state = {
      ...emptyChatState(),
      isStreaming: true,
      messages: [
        { id: 1, role: "user", content: "Explain attention" },
        { id: 2, role: "assistant", content: "Working...", events: [] },
      ],
      queuedMessages: [
        {
          id: "q-1",
          content: "Follow up on Theorem 2",
          send: ["Follow up on Theorem 2"],
          steerable: true,
          offeredTo: null,
        },
      ],
    };
    view.rerender(<ChatWorkspace />);

    const queueList = await screen.findByRole("list", {
      name: "Queued messages",
    });
    expect(queueList).toHaveTextContent("Follow up on Theorem 2");
    view.unmount();
  });

  it("initializes useLLMOptions deterministically before hydrating cached options post-mount", async () => {
    const cachedPayload = {
      active: { profile_id: "p-1", model_id: "m-1" },
      options: [
        {
          profile_id: "p-1",
          model_id: "m-1",
          profile_name: "Primary",
          model_name: "Tutor",
          model: "gpt-4o",
          provider: "openai",
          is_active_default: true,
        },
      ],
    };
    writePrincipalLocal(
      "lucern.llm_options.v1",
      JSON.stringify({ v: 1, savedAt: Date.now(), data: cachedPayload }),
    );

    const observedInitial: Array<{ loading: boolean; count: number }> = [];
    const { result, unmount } = renderHook(() => {
      const value = useLLMOptions(listLLMOptions);
      if (observedInitial.length === 0) {
        observedInitial.push({
          loading: value.loading,
          count: value.options.length,
        });
      }
      return value;
    });

    // Synchronous initial render matches SSR (loading: true, options: []),
    // then post-mount effect hydrates cached options while refreshing in background.
    expect(observedInitial[0]).toEqual({ loading: true, count: 0 });
    await waitFor(() => {
      expect(result.current.loading).toBe(false);
      expect(result.current.options).toHaveLength(1);
    });
    expect(result.current.options[0]?.model_id).toBe("m-1");
    unmount();
  });

  it("matches SSR renderToString markup during client hydrateRoot with 0 hydration warnings", async () => {
    const cachedPayload = {
      active: { profile_id: "p-1", model_id: "m-1" },
      options: [
        {
          profile_id: "p-1",
          model_id: "m-1",
          profile_name: "Primary",
          model_name: "Tutor",
          model: "gpt-4o",
          provider: "openai",
          is_active_default: true,
        },
      ],
    };
    writePrincipalLocal(
      "lucern.llm_options.v1",
      JSON.stringify({ v: 1, savedAt: Date.now(), data: cachedPayload }),
    );

    let ssrHtml = "";
    fixture.isServerRender = true;
    try {
      ssrHtml = renderToString(<ChatWorkspace />);
    } finally {
      fixture.isServerRender = false;
    }
    const container = document.createElement("div");
    container.innerHTML = ssrHtml;
    document.body.appendChild(container);

    // SSR markup already includes the real textarea and ScopeSelector radio group,
    // and excludes beige placeholder bands and empty capsule skeletons.
    expect(container.querySelector("textarea")).not.toBeNull();
    expect(
      container.querySelector('[role="radiogroup"][aria-label="Search scope"]'),
    ).not.toBeNull();
    expect(
      container.querySelector(
        "div.h-\\[36px\\].rounded-xl.bg-\\[var\\(--secondary\\)\\]",
      ),
    ).toBeNull();
    expect(
      container.querySelector(
        "span.h-\\[36px\\].w-24.rounded-full.border",
      ),
    ).toBeNull();

    const recoverableErrors: unknown[] = [];
    const errorSpy = vi.spyOn(console, "error");
    let root: ReturnType<typeof hydrateRoot> | null = null;

    await act(async () => {
      root = hydrateRoot(container, <ChatWorkspace />, {
        onRecoverableError: (err) => recoverableErrors.push(err),
      });
    });

    const hydrationWarnings = errorSpy.mock.calls
      .map((args) => args.map(String).join(" "))
      .filter((msg) => /hydrat|did not match|mismatch/i.test(msg));

    expect(recoverableErrors).toHaveLength(0);
    expect(hydrationWarnings).toHaveLength(0);

    await act(async () => {
      root?.unmount();
    });
    container.remove();
  });
});
