import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ChatStateAdapterProvider, useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { initI18n } from "@/i18n/init";

initI18n("en");
const wire = vi.hoisted(() => ({
  emit: null as ((event: StreamEvent) => void) | null,
  sent: [] as Record<string, unknown>[],
  disconnected: vi.fn(),
  accept: (() => Promise.resolve(true)) as () => Promise<boolean>,
}));
vi.mock("@/features/chat/transport/UnifiedTurnClient", () => ({ UnifiedTurnClient: class {
  connected = true;
  constructor(emit: (event: StreamEvent) => void) { wire.emit = emit; }
  connect() {}
  disconnect() { wire.disconnected(); }
  setResumeState() {}
  send(command: Record<string, unknown>) { wire.sent.push(command); }
  sendAwaitingAck(command: Record<string, unknown>) { wire.sent.push(command); return wire.accept(); }
} }));

function Harness() {
  const { state, sendMessage, cancelStreamingTurn, newSession, showCachedSession } = useChatStateAdapter();
  return <>
    <button onClick={() => void sendMessage("probability question")}>Send</button>
    <button onClick={cancelStreamingTurn}>Stop</button>
    <button onClick={() => newSession()}>Leave</button>
    <button onClick={() => showCachedSession("s1")}>Return</button>
    <div data-testid="streaming">{String(state.isStreaming)}</div>
    <div data-testid="cancel">{state.cancellationState}</div>
    <div data-testid="text">{state.messages.at(-1)?.content}</div>
  </>;
}
beforeEach(() => { wire.sent = []; wire.emit = null; wire.accept = () => Promise.resolve(true); wire.disconnected.mockClear(); });
const event = (type: StreamEvent["type"], fields: Partial<StreamEvent> = {}): StreamEvent => ({
  type, source: "chat", stage: "responding", content: "", timestamp: 100, session_id: "s1", turn_id: "t1", metadata: {}, ...fields,
});
async function start(admit = true) {
  const view = render(<ChatStateAdapterProvider><Harness /></ChatStateAdapterProvider>);
  await act(async () => { fireEvent.click(screen.getByText("Send")); });
  if (admit) act(() => wire.emit?.(event("session")));
  return view;
}

it("keeps a completed runner for late titles only while its provider is mounted", async () => {
  const view = await start();
  vi.useFakeTimers();
  try {
    act(() => wire.emit?.(event("done", { metadata: { status: "completed" } })));
    expect(wire.disconnected).not.toHaveBeenCalled();
    view.unmount();
    expect(wire.disconnected).toHaveBeenCalledTimes(1);
    act(() => vi.advanceTimersByTime(30_000));
    expect(wire.disconnected).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
});

it("does not mark the task cancelled or disconnect at the command ACK; returns to the same background task", async () => {
  await start();
  act(() => wire.emit?.(event("content", { content: "partial", seq: 1 })));
  await act(async () => { fireEvent.click(screen.getByText("Stop")); fireEvent.click(screen.getByText("Stop")); });
  expect(screen.getByTestId("streaming")).toHaveTextContent("true");
  expect(screen.getByTestId("cancel")).toHaveTextContent("accepted");
  expect(wire.sent.filter(x => x.type === "cancel_turn")).toHaveLength(1);
  expect(wire.disconnected).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Leave"));
  fireEvent.click(screen.getByText("Return"));
  expect(screen.getByTestId("cancel")).toHaveTextContent("accepted");
  act(() => wire.emit?.(event("error", { seq: 2, content: "Turn cancelled", metadata: { turn_terminal: true, status: "cancelled" } })));
  expect(screen.getByTestId("streaming")).toHaveTextContent("true");
  act(() => wire.emit?.(event("done", { seq: 3, metadata: { status: "cancelled", user_message_id: 1, assistant_message_id: 2 } })));
  expect(screen.getByTestId("streaming")).toHaveTextContent("false");
  expect(screen.getByTestId("text")).toHaveTextContent("partial");
  act(() => wire.emit?.(event("content", { seq: 4, content: "late wrong answer" })));
  expect(screen.getByTestId("text")).not.toHaveTextContent("late wrong answer");
});

it("a stop after dispatch but before admission binds to that eventual turn without another model submission", async () => {
  await start(false);
  await act(async () => { fireEvent.click(screen.getByText("Stop")); });
  expect(screen.getByTestId("cancel")).toHaveTextContent("waiting");
  await act(async () => wire.emit?.(event("session")));
  expect(wire.sent.filter(x => x.type === "start_turn")).toHaveLength(1);
  expect(wire.sent.filter(x => x.type === "cancel_turn")).toEqual([expect.objectContaining({ turn_id: "t1" })]);
  expect(screen.getByTestId("streaming")).toHaveTextContent("true");
});

it("lost cancellation ACK stays unconfirmed and retry does not submit another question", async () => {
  await start(); wire.accept = () => Promise.reject(new Error("lost ACK"));
  await act(async () => { fireEvent.click(screen.getByText("Stop")); });
  expect(screen.getByTestId("cancel")).toHaveTextContent("unconfirmed");
  const first = wire.sent.find(x => x.type === "cancel_turn");
  wire.accept = () => Promise.resolve(true);
  await act(async () => { fireEvent.click(screen.getByText("Stop")); });
  expect(wire.sent.filter(x => x.type === "cancel_turn")[1]).toEqual(first);
  expect(wire.sent.filter(x => x.type === "start_turn")).toHaveLength(1);
  expect(screen.getByTestId("streaming")).toHaveTextContent("true");
});
