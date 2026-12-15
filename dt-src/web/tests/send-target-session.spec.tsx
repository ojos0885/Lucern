import { act, render, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import {
  ChatStateAdapterProvider,
  useChatStateAdapter,
} from "@/features/chat/ChatStateAdapter";

const mocks = vi.hoisted(() => ({
  getSession: vi.fn(),
  sent: [] as Array<Record<string, unknown>>,
}));

vi.mock("@/lib/session-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/session-api")>()),
  getSession: mocks.getSession,
}));

vi.mock("@/features/chat/transport/UnifiedTurnClient", () => ({
  UnifiedTurnClient: class {
    connected = true;
    connect() {}
    disconnect() {}
    setResumeState() {}
    send(msg: Record<string, unknown>) {
      mocks.sent.push(msg);
      return true;
    }
    sendAwaitingAck(msg: Record<string, unknown>) {
      mocks.sent.push(msg);
      return Promise.resolve(true);
    }
  },
}));

function session(id: string) {
  return {
    id,
    session_id: id,
    title: `Session ${id}`,
    created_at: 1,
    updated_at: 1,
    status: "completed" as const,
    preferences: { language: "en" },
    active_turns: [],
    messages: [
      { id: 1, session_id: id, role: "user" as const, content: "Hi", events: [] },
      { id: 2, session_id: id, role: "assistant" as const, content: "Hello", events: [] },
    ],
  };
}

function Harness({
  onUpdate,
}: {
  onUpdate: (value: ReturnType<typeof useChatStateAdapter>) => void;
}) {
  const adapter = useChatStateAdapter();
  useEffect(() => {
    onUpdate(adapter);
  }, [adapter, onUpdate]);
  return null;
}

beforeEach(() => {
  mocks.sent.length = 0;
  mocks.getSession.mockReset().mockImplementation(async (id: string) => session(id));
});

it("admits a delayed send into the session captured at click time (#3416)", async () => {
  let chat: ReturnType<typeof useChatStateAdapter> | null = null;
  render(
    <ChatStateAdapterProvider>
      <Harness onUpdate={(value) => { chat = value; }} />
    </ChatStateAdapterProvider>,
  );
  await waitFor(() => expect(chat).not.toBeNull());
  await act(async () => {
    await chat!.loadSession("A");
    await chat!.loadSession("B");
  });
  expect(chat!.state.sessionId).toBe("B");

  await act(async () => {
    chat!.sendMessage("Targeted to A", undefined, undefined, undefined, undefined, {
      targetKey: "A",
    });
  });

  const start = mocks.sent.find((command) => command.type === "start_turn");
  expect(start?.session_id).toBe("A");
  expect(start?.content).toBe("Targeted to A");
});

it("pins an ask_user reply to the question's conversation across a delayed send (#3456)", async () => {
  let chat: ReturnType<typeof useChatStateAdapter> | null = null;
  mocks.getSession.mockImplementation(async (id: string) => ({
    ...session(id),
    status: "running",
    updated_at: Date.now() / 1000,
    active_turns: [{ turn_id: `turn-${id}` }],
  }));
  render(
    <ChatStateAdapterProvider>
      <Harness onUpdate={(value) => { chat = value; }} />
    </ChatStateAdapterProvider>,
  );
  await waitFor(() => expect(chat).not.toBeNull());
  await act(async () => {
    await chat!.loadSession("A");
    await chat!.loadSession("B");
  });
  expect(chat!.state.sessionId).toBe("B");

  await act(async () => {
    await chat!.submitUserReply({ text: "yes" }, "A");
  });

  expect(mocks.sent.at(-1)).toMatchObject({
    type: "submit_user_reply",
    turn_id: "turn-A",
  });
  expect(await chat!.submitUserReply({ text: "late" }, "missing")).toBe(false);
});
