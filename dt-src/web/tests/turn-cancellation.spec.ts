import { beforeEach, expect, it, vi } from "vitest";
import { TurnCancellation, pendingCancellation, type CancellationState } from "@/lib/turn-cancellation";
import { localProfile } from "./fixtures/resolved-local-profile";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";

beforeEach(() => { localStorage.clear(); updateRecoveryPrincipal(localProfile); });

it("waits for admission, deduplicates stop clicks, and retains intent after acceptance until DONE", async () => {
  const states: CancellationState[] = [];
  const send = vi.fn(async () => true);
  const control = new TurnCancellation({ workspace: "a", send, onState: s => states.push(s), onUnconfirmed: vi.fn() });
  await control.request();
  expect(states).toEqual(["waiting"]); expect(send).not.toHaveBeenCalled();
  control.bind("t1"); await control.request(); await Promise.resolve();
  expect(send).toHaveBeenCalledTimes(1); expect(states.at(-1)).toBe("accepted");
  expect(pendingCancellation("a", "t1")).toBe(control.commandId);
  control.finish(); expect(pendingCancellation("a", "t1")).toBeNull();
});

it("lost ACK permits a retry with the same identity, scoped to the original task and workspace", async () => {
  const states: CancellationState[] = [];
  const send = vi.fn().mockRejectedValueOnce(new Error("lost ACK")).mockResolvedValue(true);
  const control = new TurnCancellation({ workspace: "a", send, onState: s => states.push(s), onUnconfirmed: vi.fn() });
  control.bind("t1"); await Promise.resolve(); await Promise.resolve();
  expect(states.at(-1)).toBe("unconfirmed");
  expect(pendingCancellation("b", "t1")).toBeNull();
  await control.request();
  expect(send.mock.calls).toEqual([["t1", control.commandId], ["t1", control.commandId]]);
});

it("terminal result wins a delayed acknowledgement and later clicks cannot cancel a new turn", async () => {
  let ack!: (accepted: boolean) => void;
  const states: CancellationState[] = [];
  const send = vi.fn(() => new Promise<boolean>(resolve => { ack = resolve; }));
  const control = new TurnCancellation({ workspace: "a", send, onState: s => states.push(s), onUnconfirmed: vi.fn() });
  control.bind("t1"); control.finish(); ack(true); await Promise.resolve();
  await control.request(); control.bind("t2");
  expect(send).toHaveBeenCalledTimes(1); expect(states).toEqual(["requesting"]);
  expect(pendingCancellation("a", "t1")).toBeNull();
});
