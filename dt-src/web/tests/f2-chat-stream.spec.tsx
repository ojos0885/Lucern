import { readFileSync } from "node:fs";
import path from "node:path";
import { memo, useEffect } from "react";
import { act, render, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import MemoizedMarkdown, { markdownBlocks } from "@/components/common/MemoizedMarkdown";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import {
  ChatStateAdapterProvider,
  useChatActions,
  useChatState,
  useChatStateAdapter,
} from "@/features/chat/ChatStateAdapter";
import { useChatTurnActions } from "@/features/chat/adapter/useChatTurnActions";
import { createChatTimers } from "@/features/chat/model/chat-timers";
import type { AdapterRuntimeRefs, ProviderState } from "@/features/chat/adapter/types";
import { ChatMessageList } from "@/features/chat/messages/ChatMessageList";
import { TurnRuntimeClient } from "@/features/chat/transport/TurnRuntimeClient";
import { SOCKET_OPEN, type TurnSocket } from "@/features/chat/transport/socket";
import { initI18n } from "@/i18n/init";

class MockSocket implements TurnSocket {
  readyState = SOCKET_OPEN;
  sent: string[] = [];
  private listeners = new Map<string, Array<(ev: { data: unknown }) => void>>();

  addEventListener(type: string, listener: (ev: { data: unknown }) => void): void {
    const arr = this.listeners.get(type) ?? [];
    arr.push(listener);
    this.listeners.set(type, arr);
  }
  send(data: string): void {
    this.sent.push(data);
  }
  close(): void {
    this.readyState = 3;
    this.emit("close", { data: undefined });
  }
  open(): void {
    this.readyState = SOCKET_OPEN;
    this.emit("open", { data: undefined });
  }
  push(frame: Record<string, unknown>): void {
    this.emit("message", { data: JSON.stringify(frame) });
  }
  private emit(type: string, ev: { data: unknown }): void {
    for (const cb of this.listeners.get(type) ?? []) cb(ev);
  }
}

describe("F2 Track B: Chat Stream Coalescing, Context Split, Virtualization & Markdown", () => {
  beforeEach(() => {
    initI18n("en");
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("batches rapid content/thinking deltas via <=33ms timer and flushes synchronously on done/wait_for_input/stop", () => {
    vi.useFakeTimers();
    const socket = new MockSocket();
    const events: Array<{ type: string; content?: string; seq?: number }> = [];
    const client = new TurnRuntimeClient({
      socketFactory: () => socket,
      deltaCoalesceMs: 33,
      onEvent: (ev) =>
        events.push(ev as unknown as { type: string; content?: string; seq?: number }),
    });
    client.connect();
    socket.open();

    // Burst 50 content deltas rapidly -> buffered, not 50 separate commits
    for (let i = 1; i <= 50; i += 1) {
      socket.push({
        type: "content",
        turn_id: "t1",
        session_id: "s1",
        seq: i,
        timestamp: i,
        content: `c${i}-`,
        metadata: {},
        protocol_version: "2.0",
      });
    }
    expect(events.length).toBe(0);

    act(() => {
      vi.advanceTimersByTime(35);
    });
    expect(events).toHaveLength(1);
    expect(events[0].type).toBe("content");
    expect(events[0].content).toBe(
      Array.from({ length: 50 }, (_, idx) => `c${idx + 1}-`).join(""),
    );

    // Thinking then content -> thinking flushes before content; then done flushes content synchronously
    socket.push({
      type: "thinking",
      turn_id: "t1",
      session_id: "s1",
      seq: 51,
      timestamp: 51,
      content: "think1 ",
      metadata: {},
      protocol_version: "2.0",
    });
    socket.push({
      type: "thinking",
      turn_id: "t1",
      session_id: "s1",
      seq: 52,
      timestamp: 52,
      content: "think2",
      metadata: {},
      protocol_version: "2.0",
    });
    socket.push({
      type: "content",
      turn_id: "t1",
      session_id: "s1",
      seq: 53,
      timestamp: 53,
      content: "final-tail",
      metadata: {},
      protocol_version: "2.0",
    });
    socket.push({
      type: "done",
      turn_id: "t1",
      session_id: "s1",
      seq: 54,
      timestamp: 54,
      content: "",
      metadata: { turn_terminal: true, status: "completed" },
      protocol_version: "2.0",
    });

    expect(events.map((e) => e.type)).toEqual([
      "content",
      "thinking",
      "content",
      "done",
    ]);
    expect(events[1].content).toBe("think1 think2");
    expect(events[2].content).toBe("final-tail");

    // stop() / dispose() flushes any buffered delta before closing
    socket.push({
      type: "content",
      turn_id: "t2",
      session_id: "s1",
      seq: 1,
      timestamp: 1,
      content: "before-stop",
      metadata: {},
      protocol_version: "2.0",
    });
    expect(events).toHaveLength(4);
    client.dispose();
    expect(events).toHaveLength(5);
    expect(events[4].content).toBe("before-stop");
  });

  it("keeps useChatTurnActions callbacks referentially stable across renders", () => {
    const stateRef = { current: { selectedKey: "k1", sessions: {}, sidebarRefreshToken: 0 } as ProviderState };
    const refs = {
      stateRef,
      runtimeGeneration: { current: 0 },
      runnersRef: { current: new Map() },
      draftCounterRef: { current: 0 },
      runtimeTimers: createChatTimers(),
      pendingRegenerateRef: { current: new Map() },
      pendingResendRef: { current: new Map() },
      pendingSubmissionIdsRef: { current: new Map() },
      resolvingResendRef: { current: new Set() },
      resumedParkedTurnsRef: { current: new Set() },
      traceCacheRef: { current: {} },
      traceRequestsRef: { current: new Map() },
      loadSessionRef: { current: null },
    } as unknown as AdapterRuntimeRefs;

    const dispatch = vi.fn();
    const makeDraftKey = vi.fn(() => "draft_1");
    const ensureRunner = vi.fn();
    const sendThroughRunner = vi.fn(async () => true);
    const loadSession = vi.fn(async () => undefined);

    const { result, rerender } = renderHook(
      () =>
        useChatTurnActions({
          dispatch,
          refs,
          makeDraftKey,
          ensureRunner: ensureRunner as never,
          sendThroughRunner,
          loadSession,
        }),
    );
    const first = result.current;
    stateRef.current = { ...stateRef.current, sidebarRefreshToken: 1 };
    rerender();
    expect(result.current).toBe(first);
    expect(result.current.sendMessage).toBe(first.sendMessage);
    expect(result.current.editMessage).toBe(first.editMessage);
  });

  it("splits ChatActionsContext and ChatStateContext so actions-only consumers skip state re-renders", () => {
    let actionCommits = 0;
    let stateCommits = 0;
    let latestActions: ReturnType<typeof useChatActions> | null = null;
    let latestAdapter: ReturnType<typeof useChatStateAdapter> | null = null;

    const ActionsOnly = memo(function ActionsOnly({
      onCommit,
    }: {
      onCommit: (actions: ReturnType<typeof useChatActions>) => void;
    }) {
      const actions = useChatActions();
      useEffect(() => {
        onCommit(actions);
      });
      return <div data-testid="actions-only" />;
    });

    const StateReader = memo(function StateReader({
      onCommit,
    }: {
      onCommit: (adapter: ReturnType<typeof useChatStateAdapter>) => void;
    }) {
      const s = useChatState();
      const adapter = useChatStateAdapter();
      useEffect(() => {
        onCommit(adapter);
      });
      return (
        <div data-testid="state-reader">
          {s.state.enabledTools.join(",")}
        </div>
      );
    });

    const { getByTestId } = render(
      <ChatStateAdapterProvider>
        <ActionsOnly
          onCommit={(actions) => {
            actionCommits += 1;
            latestActions = actions;
          }}
        />
        <StateReader
          onCommit={(adapter) => {
            stateCommits += 1;
            latestAdapter = adapter;
          }}
        />
      </ChatStateAdapterProvider>,
    );

    const initialActionCommits = actionCommits;
    const initialStateCommits = stateCommits;
    expect(latestAdapter).not.toBeNull();
    expect(latestActions).not.toBeNull();

    act(() => {
      latestActions!.setTools(["rag"]);
    });

    expect(getByTestId("state-reader").textContent).toBe("rag");
    expect(stateCommits).toBeGreaterThan(initialStateCommits);
    expect(actionCommits).toBe(initialActionCommits);
  });

  it("applies content-visibility:auto; contain-intrinsic-size:auto 140px to historical chat rows only when idle", async () => {
    const messages = Array.from({ length: 10 }, (_, idx) => ({
      id: idx + 1,
      parentMessageId: idx === 0 ? null : idx,
      role: (idx % 2 === 0 ? "user" : "assistant") as "user" | "assistant",
      content: `Message ${idx + 1}`,
    }));

    const { container, rerender, unmount } = render(
      <ChatMessageList
        messages={messages}
        isStreaming={false}
        onCopyAssistantMessage={vi.fn()}
        onRegenerateMessage={vi.fn()}
        canResendLastTurn={false}
        onResendLastTurn={vi.fn()}
      />,
    );

    const rows = Array.from(container.querySelectorAll("[data-chat-message-role]"));
    expect(rows).toHaveLength(10);
    // First 4 rows (< 10 - 6) have content-visibility auto 140px
    for (let i = 0; i < 4; i += 1) {
      const style = (rows[i] as HTMLElement).style;
      expect(style.contentVisibility).toBe("auto");
      expect(style.containIntrinsicSize).toBe("auto 140px");
    }
    // Last 6 rows do not
    for (let i = 4; i < 10; i += 1) {
      expect((rows[i] as HTMLElement).style.contentVisibility).toBe("");
    }

    rerender(
      <ChatMessageList
        messages={messages}
        isStreaming={true}
        onCopyAssistantMessage={vi.fn()}
        onRegenerateMessage={vi.fn()}
        canResendLastTurn={false}
        onResendLastTurn={vi.fn()}
      />,
    );
    const streamingRows = Array.from(container.querySelectorAll("[data-chat-message-role]"));
    for (const row of streamingRows) {
      expect((row as HTMLElement).style.contentVisibility).toBe("");
    }

    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 25));
      unmount();
    });
  });

  it("caches completed markdown prefix blocks incrementally with identical AST output and 0 bare $ regressions", () => {
    const options = { remarkPlugins: [remarkGfm, remarkMath], rehypePlugins: [rehypeKatex] };
    const p1 = "## 推导\n\n设 $f(x) = x^2$，则 $f'(x) = 2x$。";
    const p2 = "$$\n\\int_0^1 x^2\\,dx = \\frac{1}{3}\n$$";
    const p3 = "最终结论已完成。";

    const s1 = `${p1}\n\n${p2}\n\n正在`;
    const s2 = `${p1}\n\n${p2}\n\n${p3}`;

    const { container, rerender } = render(
      <RichMarkdownRenderer content={s1} enableMath isStreaming />,
    );
    const firstKatex = container.querySelector(".katex");
    const firstParagraph = container.querySelector("p");
    expect(firstKatex).not.toBeNull();

    rerender(<RichMarkdownRenderer content={s2} enableMath isStreaming={false} />);
    expect(container.querySelector(".katex")).toBe(firstKatex);
    expect(container.querySelector("p")).toBe(firstParagraph);
    expect(container.querySelectorAll(".katex-error")).toHaveLength(0);

    // Block split matches full ReactMarkdown output identically
    const blocks = markdownBlocks(s2);
    expect(blocks.length).toBeGreaterThanOrEqual(4);
    const baseline = render(<ReactMarkdown {...options}>{s2}</ReactMarkdown>);
    const cached = render(<MemoizedMarkdown {...options}>{s2}</MemoizedMarkdown>);
    const canonical = (html: string) => html.replace(/>\n+</g, "><");
    expect(canonical(cached.container.innerHTML)).toBe(
      canonical(baseline.container.innerHTML),
    );
  });

  it("renders bare paragraph callouts [!KEY]/[!TIP]/[!DEF]/[!WARN]/[!NOTE] as semantic .dt-callout cards with KaTeX intact", () => {
    const md = [
      "[!KEY] Energy is conserved: $E = T + V$.",
      "",
      "[!WARN]\nDo not divide by zero when $x = 0$.",
      "",
      "[!TIP] Think of eigenvalues as stretching directions.",
      "",
      "[!DEF] A prime number exceeds 1.",
      "",
      "[!NOTE] Check boundary conditions.",
    ].join("\n");

    const { container } = render(<RichMarkdownRenderer content={md} enableMath />);
    for (const kind of ["key", "warn", "tip", "def", "note"]) {
      const card = container.querySelector(`div.dt-callout[data-callout="${kind}"]`);
      expect(card).not.toBeNull();
      expect(card?.querySelector(".dt-callout__label")).not.toBeNull();
    }
    expect(container.textContent).not.toContain("[!KEY]");
    expect(container.textContent).not.toContain("[!WARN]");
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(container.querySelectorAll(".katex-error")).toHaveLength(0);

    const css = readFileSync(
      path.resolve(process.cwd(), "app/learning-typography.css"),
      "utf8",
    );
    expect(css).toContain(":where(blockquote, div)[data-callout]");
  });

  it("keeps ComposerPet (澄鸮) wiring intact and owned chat surfaces free of ui-style-audit violations", () => {
    const workspaceSrc = readFileSync(
      path.resolve(process.cwd(), "features/chat/components/ChatWorkspace.tsx"),
      "utf8",
    );
    expect(workspaceSrc).toContain("useComposerPetEnabled");
    expect(workspaceSrc).toContain("data-composer-pet");
    expect(workspaceSrc).toContain("pet={composerPetEnabled}");

    const ownedTsxFiles = [
      "features/chat/components/ChatWorkspace.tsx",
      "features/chat/components/ChatWelcomeStage.tsx",
      "features/chat/messages/ChatMessageList.tsx",
      "components/common/MemoizedMarkdown.tsx",
      "components/common/RichMarkdownRenderer.tsx",
      "components/common/MarkdownTypography.tsx",
    ];
    for (const rel of ownedTsxFiles) {
      const src = readFileSync(path.resolve(process.cwd(), rel), "utf8");
      expect(src).not.toMatch(/\bdark:/);
      expect(src).not.toMatch(/\btransition-all\b/);
      expect(src).not.toMatch(/\bwill-change-/);
    }
  });
});
