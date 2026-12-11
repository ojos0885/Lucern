import fs from "node:fs";
import path from "node:path";
import React from "react";
import {
  act,
  cleanup,
  createEvent,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import type { ChatState } from "@/features/chat/ChatStateAdapter";
import type { MasteryTopic } from "@/lib/learning-api";

const FORBIDDEN_INTERNAL_CODES_RE =
  /\b(?:M1|M2|M3|kaoyan_track|explanation_move|u_calc|u_linalg|u_prob|univ_stem|sub_kc_id|check_[a-z_]+|KST|BKT|FSRS|L0|L1|L2)\b/;

const RAW_MATH_DOLLAR_RE = /\$\$[^$]+\$\$|\$[^$\n]{1,120}\$/;

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  saveAnnotation: vi.fn(),
  publishAnnotationsChange: vi.fn(),
  copyText: vi.fn(),
  notify: vi.fn(),
  sendMessage: vi.fn(),
  queueMessage: vi.fn(),
  submitUserReply: vi.fn(async (..._args: unknown[]) => true),
  startStepScaffoldSession: vi.fn(),
  readingCtx: {
    material: null as { material_id: string } | null,
    saveMark: vi.fn(),
  },
  topic: null as MasteryTopic | null,
  chatState: null as unknown as ChatState,
  lastComposerOnSend: null as ((content: string) => void | Promise<void>) | null,
}));

vi.mock("next/navigation", async (importOriginal) => {
  const actual = await importOriginal<typeof import("next/navigation")>();
  return {
    ...actual,
    useRouter: () => ({
      push: vi.fn(),
      replace: vi.fn(),
      back: vi.fn(),
      forward: vi.fn(),
      prefetch: vi.fn(),
      refresh: vi.fn(),
    }),
    useSearchParams: () => new URLSearchParams(""),
    usePathname: () => "/chat",
  };
});

vi.mock("@/lib/api", () => ({
  apiUrl: (url: string) => url,
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
}));

vi.mock("@/lib/reading-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    saveAnnotation: (...args: unknown[]) => mocks.saveAnnotation(...args),
  };
});

vi.mock("@/lib/reading-annotation-sync", () => ({
  publishAnnotationsChange: (...args: unknown[]) =>
    mocks.publishAnnotationsChange(...args),
  subscribeToAnnotationsChange: () => () => undefined,
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material: mocks.readingCtx.material,
    annotations: [],
    loading: false,
    error: null,
    openMaterial: vi.fn(),
    closeMaterial: vi.fn(),
    saveMark: (...args: unknown[]) => mocks.readingCtx.saveMark(...args),
    removeMark: vi.fn(),
    mergeMark: vi.fn(),
    dismissError: vi.fn(),
    setError: vi.fn(),
    reportViewport: vi.fn(),
  }),
}));

vi.mock("@/lib/clipboard", () => ({
  copyText: (...args: unknown[]) => mocks.copyText(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: mocks.chatState,
    setTools: vi.fn(),
    setCapability: vi.fn(),
    configureSession: vi.fn(),
    setKBs: vi.fn(),
    setLLMSelection: vi.fn(),
    setPersonaSelection: vi.fn(),
    setAnswerBy: vi.fn(),
    setResourceSelection: vi.fn(),
    setReplyLanguageOverride: vi.fn(() => Promise.resolve()),
    sendMessage: (...args: unknown[]) => mocks.sendMessage(...args),
    queueMessage: (...args: unknown[]) => mocks.queueMessage(...args),
    withdrawQueuedMessage: vi.fn(),
    cancelStreamingTurn: vi.fn(),
    submitUserReply: (...args: unknown[]) => mocks.submitUserReply(...args),
    regenerateLastMessage: vi.fn(),
    resendLastMessage: vi.fn(),
    deleteTurn: vi.fn(async () => ({
      detachedThreadIds: [],
      deletedMessageIds: [],
    })),
    discardFailedSubmission: vi.fn(),
    retryFailedSubmission: vi.fn(),
    editMessage: vi.fn(),
    switchBranch: vi.fn(),
    loadMessageTrace: vi.fn(async () => undefined),
    releaseMessageTrace: vi.fn(),
    setMasterySessionMode: vi.fn(),
    newSession: vi.fn(() => "draft:general"),
    loadSession: vi.fn(async () => []),
    showCachedSession: vi.fn(() => false),
    renameSessionTitle: vi.fn(async () => undefined),
  }),
}));

vi.mock("@/features/chat/controllers/useChatRouteSession", () => ({
  useChatRouteSession: () => ({
    sessionId: null,
    router: { push: vi.fn(), replace: vi.fn() },
  }),
}));

vi.mock("@/context/AppShellContext", () => ({
  useAppShell: () => ({
    setActiveSessionId: vi.fn(),
    setFullscreenOnboarding: vi.fn(),
    language: "en",
  }),
  useOptionalAppShell: () => null,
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

vi.mock("@/hooks/useWorkspaceChatActions", () => ({
  useWorkspaceChatActions: () => ({
    capabilities: [{ value: "", label: "Chat", description: "", allowedTools: [] }],
    activeCapabilityValue: "",
    selectCapability: vi.fn(),
  }),
}));

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityCatalog: () => ({
    capabilities: [{ value: "", label: "Chat", description: "", allowedTools: [] }],
    visibleCapabilities: [{ value: "", label: "Chat", description: "", allowedTools: [] }],
    isLoading: false,
  }),
}));

vi.mock("@/hooks/useLLMOptions", () => ({
  useLLMOptions: () => ({
    options: [
      {
        id: "default",
        label: "Test Model",
        provider: "openai",
        model: "gpt-4o",
        is_default: true,
      },
    ],
    activeDefault: {
      id: "default",
      label: "Test Model",
      provider: "openai",
      model: "gpt-4o",
      is_default: true,
    },
    loading: false,
    error: "",
    refresh: vi.fn(),
  }),
}));

vi.mock("@/hooks/useContextBudget", () => ({
  useContextBudget: () => null,
}));

vi.mock("@/lib/learning-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchWeeklyPacingPlan: vi.fn().mockResolvedValue(null),
    startStepScaffoldSession: (...args: unknown[]) =>
      mocks.startStepScaffoldSession(...args),
    fetchMasteryAskHint: vi.fn().mockResolvedValue(""),
  };
});

vi.mock("@/hooks/useMasteryStudySession", () => ({
  useMasteryStudySession: () => ({
    topic: mocks.topic,
    topicError: null,
    knowledgeBases: [],
    sessionError: null,
    sessionLoading: false,
    sessionMode: "study" as const,
    refreshTopic: vi.fn(),
  }),
}));

vi.mock("@/hooks/useResearchOutlineContinuation", () => ({
  useResearchOutlineContinuation: () => vi.fn(),
}));

vi.mock("@/hooks/useMasteryOpening", () => ({
  useMasteryOpening: () => undefined,
}));

vi.mock("@/components/learning/AmbientAutopilotStrip", () => ({
  AmbientAutopilotStrip: () => null,
}));

vi.mock("@/lib/attachment-limits", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/attachment-limits")>();
  return {
    ...actual,
    useAttachmentLimits: () => actual.DEFAULT_ATTACHMENT_LIMITS,
  };
});

vi.mock("@/features/knowledge/api/catalog", () => ({
  listKnowledgeBases: vi.fn(async () => []),
}));

vi.mock("@/components/chat/home/LazySessionViewerPanel", async () => {
  const { forwardRef, useImperativeHandle } = await import("react");
  return {
    default: forwardRef(function StubViewer(_props: unknown, ref) {
      useImperativeHandle(ref, () => ({ openSideChatTab: vi.fn() }), []);
      return null;
    }),
  };
});

vi.mock("@/components/chat/home/ChatViewerBridges", () => ({
  ChatViewerBridges: () => null,
}));

vi.mock("@/components/voice/SelectionSpeechToolbar", () => ({
  SelectionSpeechToolbar: () => null,
}));

vi.mock("@/components/voice/SpeechButton", () => ({
  PlayAudioButton: ({ className }: { className?: string }) => (
    <button type="button" className={className}>
      Read aloud
    </button>
  ),
}));

vi.mock("@/components/chat/home/ResponderList", () => ({
  default: () => null,
}));

vi.mock("@/components/chat/home/ChatComposer", () => ({
  default: ({
    onSend,
    trayEnd,
    inputHeader,
  }: {
    onSend?: (content: string) => void | Promise<void>;
    trayEnd?: React.ReactNode;
    inputHeader?: React.ReactNode;
  }) => {
    mocks.lastComposerOnSend = onSend ?? null;
    return (
      <div data-testid="stub-chat-composer">
        {inputHeader}
        <button
          type="button"
          data-testid="stub-send-btw"
          onClick={() => void onSend?.("/btw What is Bayes rule?")}
        >
          Send BTW
        </button>
        <button
          type="button"
          data-testid="stub-send-normal"
          onClick={() => void onSend?.("Explain chain rule")}
        >
          Send Normal
        </button>
        {trayEnd}
      </div>
    );
  },
}));

vi.mock("@/components/chat/home/StarterSuggestions", () => ({
  default: () => null,
}));

vi.mock("@/components/chat/home/TurnNavigator", () => ({
  TurnNavigator: () => null,
}));

vi.mock("@/components/chat/preview/FilePreviewDrawer", () => ({
  default: () => null,
}));

vi.mock("@/components/watching/WatchingWorkspace", () => ({
  WatchingSessionBridge: () => null,
  WatchingSurface: () => null,
}));

vi.mock("@/components/watching/WatchingPane", () => ({
  WatchingPane: () => null,
  WATCHING_ASK_EVENT: "dt:watching-ask",
}));

import { askBtw, type BtwResponse } from "@/lib/session-api";
import { BtwOverlay } from "@/components/shared/BtwOverlay";
import StandaloneComposer from "@/components/chat/home/StandaloneComposer";
import { MasteryComposer } from "@/components/space/learning/MasteryComposer";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import { ReadingComposer } from "@/components/reading/workspace/ReadingComposer";
import SelectionActions from "@/features/chat/components/SelectionActions";
import ChatWorkspace from "@/features/chat/components/ChatWorkspace";

function makeChatState(overrides: Partial<ChatState> = {}): ChatState {
  return {
    sessionKey: "sess_p4_chat",
    courseId: "",
    sessionId: "sess_p4_chat",
    sessionTitle: "Calculus Study",
    enabledTools: [],
    activeCapability: "",
    workspaceMode: null,
    workspaceId: "ws-p4",
    knowledgeBases: [],
    llmSelection: null,
    personaSelection: "",
    answerBy: "",
    resourceSelection: { skills: [], mcp: [] },
    replyLanguageOverride: null,
    createTarget: "",
    messages: [],
    queuedMessages: [],
    selectedBranches: {},
    isStreaming: false,
    lastTurnFailed: false,
    submissionFailed: false,
    submissionNotSaved: false,
    submissionNeedsReview: false,
    activeTurnId: null,
    turnStage: null,
    language: "en",
    ...overrides,
  } as ChatState;
}

function makeUnivTopic(): MasteryTopic {
  return {
    path_id: "path_u_calc_btw",
    name: "Calculus I",
    atlas_subject_id: "u_calc",
    placement_completed: true,
    session_count: 1,
    path_revision: 1,
    updated_at: 1700000000,
    metadata: {
      path_id: "path_u_calc_btw",
      goal: "Calculus I",
      description: "",
      emoji: "∫",
      map_seed: 1,
      status: "active",
      created_at: 1700000000,
      updated_at: 1700000000,
    },
    sources: [],
    reviews: [],
    learner_profile: null,
    next: {
      action: "study",
      knowledge_point_id: "u_calc.u01.t01.s01",
      knowledge_point_name: "Taylor Expansion",
      knowledge_point_type: "concept",
      status: "learning",
      gate: "quantitative",
      mastery: 0.4,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0.1,
      pending_prompt: "",
      session_id: "sess_p4_mastery",
    },
    map: {
      name: "Calculus I",
      counts: { mastered: 0, learning: 1, new: 0, total: 1 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "u01",
          name: "Limits & Derivatives",
          objective: "Master limits",
          order: 1,
          mastered: 0,
          total: 1,
          knowledge_points: [
            {
              id: "u_calc.u01.t01.s01",
              name: "Taylor Expansion",
              type: "concept",
              prerequisite_ids: [],
              topic_source_ids: [],
              status: "learning",
              mastery: 0.4,
              mastery_source: "",
              override_note: "",
            },
          ],
        },
      ],
    },
  } as MasteryTopic;
}

function okBtwJson(overrides: Partial<BtwResponse> = {}): BtwResponse {
  return {
    answer: "By Taylor's theorem, $e^x = \\sum_{n=0}^{\\infty} \\frac{x^n}{n!}$.",
    spoiler_guarded: false,
    spoiler_notice: "",
    status: "ok",
    copyable_prompt: "",
    latency_ms: 42,
    ...overrides,
  };
}

describe("Phase 4 Track 4C · M3 /btw API, Overlay, Entry Points & i18n", () => {
  beforeAll(async () => {
    await initI18n("en");
  });

  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    mocks.chatState = makeChatState();
    mocks.topic = makeUnivTopic();
    mocks.readingCtx.material = null;
    mocks.readingCtx.saveMark.mockResolvedValue(true);
    mocks.saveAnnotation.mockResolvedValue({ annotation_id: "ann_btw_1" });
    mocks.copyText.mockResolvedValue(undefined);
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url === "/api/chat/btw") {
        return {
          ok: true,
          status: 200,
          json: async () => okBtwJson(),
        };
      }
      if (url === "/api/settings") {
        return { ok: true, status: 200, json: async () => ({ ui: {} }) };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("askBtw posts to /api/chat/btw omitting undefined keys and preserving AbortSignal", async () => {
    const controller = new AbortController();
    const res = await askBtw(
      {
        question: "Why does $e^x$ equal its derivative?",
        parent_session_id: "sess_1",
        context_excerpt: undefined,
        material_id: undefined,
        locator: "12",
        step_scaffold_session_id: undefined,
        language: "en",
      },
      { signal: controller.signal },
    );

    expect(res.status).toBe("ok");
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    const [url, init] = mocks.apiFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/chat/btw");
    expect(init.method).toBe("POST");
    expect(init.signal).toBe(controller.signal);

    const parsedBody = JSON.parse(String(init.body)) as Record<string, unknown>;
    expect(parsedBody).toEqual({
      question: "Why does $e^x$ equal its derivative?",
      parent_session_id: "sess_1",
      locator: "12",
      language: "en",
    });
    expect("context_excerpt" in parsedBody).toBe(false);
    expect("material_id" in parsedBody).toBe(false);
    expect("step_scaffold_session_id" in parsedBody).toBe(false);
  });

  it("BtwOverlay auto-submits initialQuestion, renders KaTeX with zero raw $, and closes on Esc (respecting IME)", async () => {
    const onClose = vi.fn();
    render(
      <BtwOverlay
        open
        onClose={onClose}
        initialQuestion="Explain $e^x$"
        contextExcerpt="Consider $\\frac{d}{dx} e^x = e^x$."
        parentSessionId="sess_p4"
      />,
    );

    const answerBox = await screen.findByTestId("btw-answer-text");
    expect(answerBox.querySelector(".katex")).toBeTruthy();
    expect(answerBox.querySelectorAll(".katex-error")).toHaveLength(0);
    expect(answerBox.textContent).not.toMatch(RAW_MATH_DOLLAR_RE);

    // IME composing Escape must NOT close
    fireEvent.keyDown(window, { key: "Escape", isComposing: true });
    expect(onClose).not.toHaveBeenCalled();

    // Non-composing Escape closes
    fireEvent.keyDown(window, { key: "Escape", isComposing: false });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("BtwOverlay displays spoiler_guarded notice and no_llm_configured copyable prompt", async () => {
    mocks.apiFetch
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () =>
          okBtwJson({
            answer: "Think about the limit definition $\\lim_{h\\to 0}\\frac{e^h-1}{h}$.",
            spoiler_guarded: true,
            spoiler_notice: "Independent practice active: final step withheld.",
          }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () =>
          okBtwJson({
            answer: "",
            spoiler_guarded: false,
            spoiler_notice: "",
            status: "no_llm_configured",
            copyable_prompt: "Spoiler-safe prompt: explain Taylor series intuition.",
          }),
      });

    render(
      <BtwOverlay
        open
        onClose={vi.fn()}
        initialQuestion="Give me the next step"
        stepScaffoldSessionId="scaffold_1"
      />,
    );

    const spoilerBanner = await screen.findByTestId("btw-spoiler-banner");
    expect(spoilerBanner).toHaveTextContent(
      "Independent practice active: final step withheld.",
    );

    // Follow-up triggers no_llm_configured without calling main chat
    const followupInput = screen.getByTestId("btw-followup-input");
    fireEvent.change(followupInput, { target: { value: "Can you elaborate?" } });
    fireEvent.click(screen.getByTestId("btw-submit-btn"));

    const noLlmBox = await screen.findByTestId("btw-no-llm-box");
    expect(noLlmBox).toHaveTextContent(
      "Spoiler-safe prompt: explain Taylor series intuition.",
    );
    fireEvent.click(screen.getByTestId("btw-copy-prompt-btn"));
    await waitFor(() =>
      expect(mocks.copyText).toHaveBeenCalledWith(
        "Spoiler-safe prompt: explain Taylor series intuition.",
      ),
    );
    expect(mocks.sendMessage).not.toHaveBeenCalled();
    expect(mocks.submitUserReply).not.toHaveBeenCalled();
    expect(mocks.startStepScaffoldSession).not.toHaveBeenCalled();
  });

  it("BtwOverlay prevents IME composing Enter submission on btw-followup-input and keeps draft intact", async () => {
    render(<BtwOverlay open onClose={vi.fn()} />);

    const followupInput = (await screen.findByTestId(
      "btw-followup-input",
    )) as HTMLInputElement;
    expect(followupInput).toHaveAttribute("maxLength", "1000");

    fireEvent.change(followupInput, { target: { value: "shuxue" } });
    expect(followupInput.value).toBe("shuxue");

    const composingEnter = createEvent.keyDown(followupInput, {
      key: "Enter",
      code: "Enter",
      keyCode: 229,
      isComposing: true,
    });
    fireEvent(followupInput, composingEnter);

    expect(composingEnter.defaultPrevented).toBe(true);
    expect(followupInput.value).toBe("shuxue");
    expect(mocks.apiFetch).not.toHaveBeenCalled();

    const nonComposingEnter = createEvent.keyDown(followupInput, {
      key: "Enter",
      code: "Enter",
      isComposing: false,
    });
    fireEvent(followupInput, nonComposingEnter);
    expect(nonComposingEnter.defaultPrevented).toBe(false);
  });

  it("BtwOverlay blocks Safari compositionEnd synchronous Enter/submit grace turn and allows post-turn Enter submission", async () => {
    render(<BtwOverlay open onClose={vi.fn()} />);

    const followupInput = (await screen.findByTestId(
      "btw-followup-input",
    )) as HTMLInputElement;
    const form = followupInput.closest("form");
    expect(form).not.toBeNull();

    fireEvent.compositionStart(followupInput);
    fireEvent.change(followupInput, { target: { value: "shuxue" } });
    fireEvent.compositionEnd(followupInput);

    // Synchronous confirming Enter in the same event turn as compositionEnd
    const graceEnter = createEvent.keyDown(followupInput, {
      key: "Enter",
      code: "Enter",
      keyCode: 13,
      isComposing: false,
    });
    fireEvent(followupInput, graceEnter);
    expect(graceEnter.defaultPrevented).toBe(true);
    expect(followupInput.value).toBe("shuxue");
    expect(mocks.apiFetch).not.toHaveBeenCalled();

    // Synchronous <form> submit in the same event turn is also blocked
    fireEvent.submit(form!);
    expect(followupInput.value).toBe("shuxue");
    expect(mocks.apiFetch).not.toHaveBeenCalled();

    // Flush the macrotask turn (useImeComposing setTimeout(..., 0))
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    const confirmedEnter = createEvent.keyDown(followupInput, {
      key: "Enter",
      code: "Enter",
      keyCode: 13,
      isComposing: false,
    });
    fireEvent(followupInput, confirmedEnter);
    expect(confirmedEnter.defaultPrevented).toBe(false);
    if (!confirmedEnter.defaultPrevented) {
      fireEvent.submit(form!);
    }

    await screen.findByTestId("btw-answer-text");
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    expect(followupInput.value).toBe("");
  });

  it("BtwOverlay blocks Enter during active composition and Safari Process keyCode 229 events", async () => {
    render(<BtwOverlay open onClose={vi.fn()} />);

    const followupInput = (await screen.findByTestId(
      "btw-followup-input",
    )) as HTMLInputElement;

    fireEvent.compositionStart(followupInput);
    fireEvent.change(followupInput, { target: { value: "shuxue" } });

    const activeComposingEnter = createEvent.keyDown(followupInput, {
      key: "Enter",
      code: "Enter",
      keyCode: 13,
      isComposing: false,
    });
    fireEvent(followupInput, activeComposingEnter);
    expect(activeComposingEnter.defaultPrevented).toBe(true);
    expect(followupInput.value).toBe("shuxue");
    expect(mocks.apiFetch).not.toHaveBeenCalled();

    fireEvent.compositionEnd(followupInput);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    const processEnter = createEvent.keyDown(followupInput, {
      key: "Process",
      code: "Enter",
      keyCode: 229,
      isComposing: false,
    });
    fireEvent(followupInput, processEnter);
    expect(processEnter.defaultPrevented).toBe(true);
    expect(followupInput.value).toBe("shuxue");
    expect(mocks.apiFetch).not.toHaveBeenCalled();
  });

  it("BtwOverlay ignores Escape during active IME composition and resets composing state when closed mid-composition", async () => {
    const onClose = vi.fn();
    const { rerender } = render(<BtwOverlay open onClose={onClose} />);

    const followupInput = (await screen.findByTestId(
      "btw-followup-input",
    )) as HTMLInputElement;

    fireEvent.compositionStart(followupInput);
    fireEvent.keyDown(window, { key: "Escape", isComposing: false });
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.compositionEnd(followupInput);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    fireEvent.keyDown(window, { key: "Escape", isComposing: false });
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.compositionStart(followupInput);
    rerender(<BtwOverlay open={false} onClose={onClose} />);
    rerender(<BtwOverlay open onClose={onClose} />);

    const reopenedInput = (await screen.findByTestId(
      "btw-followup-input",
    )) as HTMLInputElement;
    const postReopenEnter = createEvent.keyDown(reopenedInput, {
      key: "Enter",
      code: "Enter",
      keyCode: 13,
      isComposing: false,
    });
    fireEvent(reopenedInput, postReopenEnter);
    expect(postReopenEnter.defaultPrevented).toBe(false);

    fireEvent.keyDown(window, { key: "Escape", isComposing: false });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("BtwOverlay bounds question <= 1000 chars and context_excerpt <= 3000 chars when calling askBtw", async () => {
    const longQuestion = "q".repeat(1250);
    const longExcerpt = "c".repeat(3500);

    render(
      <BtwOverlay
        open
        onClose={vi.fn()}
        initialQuestion={longQuestion}
        contextExcerpt={longExcerpt}
      />,
    );

    await screen.findByTestId("btw-answer-text");
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    const [, firstInit] = mocks.apiFetch.mock.calls[0] as [string, RequestInit];
    const firstBody = JSON.parse(String(firstInit.body)) as {
      question: string;
      context_excerpt?: string;
    };
    expect(firstBody.question).toHaveLength(1000);
    expect(firstBody.context_excerpt).toHaveLength(3000);

    const followupInput = screen.getByTestId("btw-followup-input");
    fireEvent.change(followupInput, { target: { value: "f".repeat(1100) } });
    fireEvent.click(screen.getByTestId("btw-submit-btn"));

    await waitFor(() => expect(mocks.apiFetch).toHaveBeenCalledTimes(2));
    const [, secondInit] = mocks.apiFetch.mock.calls[1] as [string, RequestInit];
    const secondBody = JSON.parse(String(secondInit.body)) as {
      question: string;
      context_excerpt?: string;
    };
    expect(secondBody.question).toHaveLength(1000);
    expect(secondBody.context_excerpt).toHaveLength(3000);
  });

  it("BtwOverlay [Save to lesson notes] uses saveMark/saveAnnotation when materialId is set and clipboard fallback when absent", async () => {
    // Case 1: Active ReadingContext matches materialId -> saveMark
    mocks.readingCtx.material = { material_id: "mat_calc_1" };
    const { unmount } = render(
      <BtwOverlay
        open
        onClose={vi.fn()}
        initialQuestion="What is Cauchy criterion?"
        materialId="mat_calc_1"
        locator={7.8}
      />,
    );

    await screen.findByTestId("btw-answer-text");
    fireEvent.click(screen.getByTestId("btw-save-note-btn"));
    await waitFor(() => expect(mocks.readingCtx.saveMark).toHaveBeenCalledTimes(1));
    expect(mocks.readingCtx.saveMark.mock.calls[0][0]).toMatchObject({
      locator: 7,
      kind: "note",
      color: "yellow",
      quote: "What is Cauchy criterion?",
    });
    expect(mocks.notify).toHaveBeenCalledWith("Saved to lesson notes", {
      tone: "success",
    });
    unmount();

    // Case 2: materialId without matching ReadingContext -> saveAnnotation + publishAnnotationsChange
    vi.clearAllMocks();
    mocks.readingCtx.material = null;
    const { unmount: unmount2 } = render(
      <BtwOverlay
        open
        onClose={vi.fn()}
        initialQuestion="What is uniform convergence?"
        materialId="mat_ext_2"
        locator="15"
      />,
    );
    await screen.findByTestId("btw-answer-text");
    fireEvent.click(screen.getByTestId("btw-save-note-btn"));
    await waitFor(() =>
      expect(mocks.saveAnnotation).toHaveBeenCalledWith(
        "mat_ext_2",
        expect.objectContaining({ locator: 15, kind: "note" }),
      ),
    );
    expect(mocks.publishAnnotationsChange).toHaveBeenCalledWith("mat_ext_2");
    unmount2();

    // Case 3: No materialId -> copyText clipboard fallback
    vi.clearAllMocks();
    render(
      <BtwOverlay
        open
        onClose={vi.fn()}
        initialQuestion="What is Rolle's theorem?"
      />,
    );
    await screen.findByTestId("btw-answer-text");
    fireEvent.click(screen.getByTestId("btw-save-note-btn"));
    await waitFor(() => expect(mocks.copyText).toHaveBeenCalledTimes(1));
    expect(mocks.saveAnnotation).not.toHaveBeenCalled();
    expect(mocks.notify).toHaveBeenCalledWith("Copied Q&A to clipboard", {
      tone: "success",
    });
  });

  it("StandaloneComposer and MasteryComposer intercept /btw without touching onSubmit", async () => {
    const onSubmit = vi.fn();
    const onTriggerBtw = vi.fn();

    render(
      <StandaloneComposer
        isStreaming={false}
        hasMessages={false}
        onSubmit={onSubmit}
        onCancelStreaming={vi.fn()}
        onTriggerBtw={onTriggerBtw}
      />,
    );
    await act(async () => {});

    fireEvent.click(screen.getByTestId("stub-send-btw"));
    expect(onTriggerBtw).toHaveBeenCalledWith("What is Bayes rule?");
    expect(onSubmit).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("stub-send-normal"));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    cleanup();

    const onMasteryBtw = vi.fn();
    render(
      <MasteryComposer
        placeholder="Ask tutor"
        onTriggerBtw={onMasteryBtw}
        subjectId="u_calc"
      />,
    );
    await act(async () => {});
    fireEvent.click(screen.getByTestId("stub-send-btw"));
    expect(onMasteryBtw).toHaveBeenCalledWith("What is Bayes rule?");
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it("ReadingComposer triggers dt:reading-open-btw and falls back to local BtwOverlay when standalone", async () => {
    render(
      <ReadingComposer
        placeholder="Ask about book"
        selection={{ quote: "Mean Value Theorem", locator: 14 }}
        onSent={vi.fn()}
        onRemoveSelection={vi.fn()}
        linkedSessionIds={[]}
        material={{
          material_id: "mat_read_1",
          title: "Calculus",
          knowledge_base: "",
        } as never}
      />,
    );
    await act(async () => {});

    // Click trayEnd button -> no host listener prevents default -> local BtwOverlay opens
    fireEvent.click(screen.getByTestId("reading-composer-btw-btn"));
    const overlay = await screen.findByTestId("btw-overlay");
    expect(overlay).toBeInTheDocument();
    expect(screen.getByTestId("btw-context-excerpt")).toHaveTextContent(
      "Mean Value Theorem",
    );

    // Close and verify /btw command also dispatches cancelable dt:reading-open-btw
    fireEvent.click(screen.getByTestId("btw-close-btn"));
    const hostEvents: Array<Record<string, unknown>> = [];
    const listener = (ev: Event) => {
      ev.preventDefault();
      hostEvents.push((ev as CustomEvent<Record<string, unknown>>).detail);
    };
    window.addEventListener("dt:reading-open-btw", listener);
    fireEvent.click(screen.getByTestId("stub-send-btw"));
    window.removeEventListener("dt:reading-open-btw", listener);

    expect(hostEvents).toEqual([
      {
        initialQuestion: "What is Bayes rule?",
        contextExcerpt: "Mean Value Theorem",
      },
    ]);
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it("SelectionActions preserves 272px width by default and widens to 356px with onAskBtw", () => {
    const { rerender } = render(
      <SelectionActions
        anchor={{ left: 40, right: 320, top: 180, bottom: 200 }}
        text="Selected formula"
        agents={[]}
        onAddToChat={vi.fn()}
        onAsk={vi.fn()}
        onDismiss={vi.fn()}
      />,
    );
    const toolbarDefault = screen.getByRole("toolbar");
    expect(toolbarDefault.style.width).toBe("272px");
    expect(screen.queryByTestId("selection-ask-btw-btn")).not.toBeInTheDocument();

    const onAskBtw = vi.fn();
    rerender(
      <SelectionActions
        anchor={{ left: 40, right: 380, top: 180, bottom: 200 }}
        text="Selected formula"
        agents={[]}
        onAddToChat={vi.fn()}
        onAsk={vi.fn()}
        onAskBtw={onAskBtw}
        onDismiss={vi.fn()}
      />,
    );
    expect(screen.getByRole("toolbar").style.width).toBe("356px");
    const btwBtn = screen.getByTestId("selection-ask-btw-btn");
    expect(btwBtn).toHaveClass("whitespace-nowrap");
    fireEvent.click(btwBtn);
    expect(onAskBtw).toHaveBeenCalledWith("Selected formula");
  });

  it("ChatWorkspace intercepts /btw before sendMessage/queueMessage and opens BtwOverlay via Alt+/ and tray button", async () => {
    render(<ChatWorkspace />);

    // 1. /btw in handleSend
    await act(async () => {
      await mocks.lastComposerOnSend?.("/btw Why is harmonic series divergent?");
    });
    expect(mocks.sendMessage).not.toHaveBeenCalled();
    expect(mocks.queueMessage).not.toHaveBeenCalled();
    await screen.findByTestId("btw-answer-text");
    expect(mocks.apiFetch).toHaveBeenCalledWith(
      "/api/chat/btw",
      expect.objectContaining({ method: "POST" }),
    );

    fireEvent.click(screen.getByTestId("btw-close-btn"));
    expect(screen.queryByTestId("btw-overlay")).not.toBeInTheDocument();

    // 2. Alt+/ opens overlay
    fireEvent.keyDown(window, { key: "/", code: "Slash", altKey: true });
    expect(await screen.findByTestId("btw-overlay")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("btw-close-btn"));

    // 3. trayEnd [Side question] button opens overlay
    fireEvent.click(screen.getByTestId("chat-composer-btw-btn"));
    expect(await screen.findByTestId("btw-overlay")).toBeInTheDocument();
  });

  it("MasteryStudy opens BtwOverlay from capsule pill and Alt+/ without disturbing main session", async () => {
    mocks.startStepScaffoldSession.mockResolvedValueOnce({
      session_id: "scaffold_u_calc_1",
      path_id: "path_u_calc_btw",
      problem_id: "prob_uc_1",
      atlas_kc_id: "u_calc.u01.t01.s01",
      subject_id: "u_calc",
      unit_id: "u01",
      kc_name_zh: "Taylor Expansion",
      mode: "L1",
      phase: "p4_l1_scaffold",
      discipline_family: "math",
      mastery_tier: "unseen",
      stem_zh: "Expand $e^x$.",
      stem_en: "Expand $e^x$.",
      angle: "standard",
      unseen: false,
      explicit_worked_example_mode: false,
      can_use_hints: true,
      cbm_required: false,
      current_step_index: 0,
      total_steps: 1,
      completed_step_ids: [],
      hint_levels_used: {},
      steps: [
        {
          step_id: "s1",
          step_index: 1,
          kc_id: "u_calc.u01.t01.s01",
          prompt_zh: "Find $f'(0)$:",
          prompt_en: "Find $f'(0)$:",
          answer_type: "numeric",
          options: [],
          quantity_kind: "default",
          enforce_target_unit: false,
          unit_suffix: "",
          completed: false,
          hint_level_used: 0,
          max_hints: 3,
          action_zh: "",
          why_zh: "",
          worked_answer: null,
        },
      ],
      concept_rubric: [],
      completed: false,
      independent_pass: false,
      visualizer_engine: "",
      visualizer_template_id: "",
    });

    render(<MasteryStudy pathId="path_u_calc_btw" />);
    await act(async () => {});

    fireEvent.click(screen.getByTestId("launch-step-scaffold-btn"));
    const pill = await screen.findByTestId("mastery-composer-btw-pill");
    fireEvent.click(pill);
    expect(await screen.findByTestId("btw-overlay")).toBeInTheDocument();

    fireEvent.change(screen.getByTestId("btw-followup-input"), {
      target: { value: "What is $0!$?" },
    });
    fireEvent.click(screen.getByTestId("btw-submit-btn"));
    await screen.findByTestId("btw-answer-text");

    const btwCall = mocks.apiFetch.mock.calls.find(
      ([url]) => url === "/api/chat/btw",
    ) as [string, RequestInit] | undefined;
    expect(btwCall).toBeTruthy();
    expect(JSON.parse(String(btwCall?.[1].body))).toMatchObject({
      parent_session_id: "sess_p4_chat",
      step_scaffold_session_id: "scaffold_u_calc_1",
    });

    fireEvent.click(screen.getByTestId("btw-close-btn"));
    expect(screen.queryByTestId("btw-overlay")).not.toBeInTheDocument();

    fireEvent.keyDown(window, { key: "/", code: "Slash", altKey: true });
    expect(await screen.findByTestId("btw-overlay")).toBeInTheDocument();
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it("phase4_ui.* keys merged in {en,zh}/app.json have exact 51-key parity, placeholder parity, and zero internal jargon", () => {
    const localesDir = path.resolve(process.cwd(), "locales");
    const enAll = JSON.parse(
      fs.readFileSync(path.join(localesDir, "en", "app.json"), "utf8"),
    ) as Record<string, string>;
    const zhAll = JSON.parse(
      fs.readFileSync(path.join(localesDir, "zh", "app.json"), "utf8"),
    ) as Record<string, string>;

    const enKeys = Object.keys(enAll)
      .filter((k) => k.startsWith("phase4_ui."))
      .sort();
    const zhKeys = Object.keys(zhAll)
      .filter((k) => k.startsWith("phase4_ui."))
      .sort();

    expect(enKeys).toHaveLength(51);
    expect(enKeys).toEqual(zhKeys);

    const extractPlaceholders = (s: string) =>
      [...s.matchAll(/\{\{\s*([^{}]+?)\s*\}\}/g)].map((m) => m[1].trim()).sort();

    for (const key of enKeys) {
      const enVal = enAll[key];
      const zhVal = zhAll[key];
      expect(enVal.trim().length, `${key} en non-empty`).toBeGreaterThan(0);
      expect(zhVal.trim().length, `${key} zh non-empty`).toBeGreaterThan(0);
      expect(extractPlaceholders(enVal), `${key} placeholder parity`).toEqual(
        extractPlaceholders(zhVal),
      );
      expect(enVal, `${key} en jargon`).not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);
      expect(zhVal, `${key} zh jargon`).not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);
      expect(enVal, `${key} en raw $`).not.toMatch(RAW_MATH_DOLLAR_RE);
      expect(zhVal, `${key} zh raw $`).not.toMatch(RAW_MATH_DOLLAR_RE);
      expect(enVal, `${key} en /api/`).not.toContain("/api/");
      expect(zhVal, `${key} zh /api/`).not.toContain("/api/");
    }
  });
});
