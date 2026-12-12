import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { FamilyProfileSwitcher } from "@/features/family-profiles/components/FamilyProfileSwitcher";
import { invalidateAuthStatusCache } from "@/lib/auth";
import { useAnswerDraft } from "@/hooks/useAnswerDraft";
import { readAnswerDraft, saveAnswerDraft, type AnswerDraft } from "@/lib/answer-drafts";
import {
  readCaptureCursor, readPocketOutbox, runUnifiedDeltaSync, writeCaptureCursor, writePocketOutbox,
} from "@/lib/deterministic-sync";
import { principalStorageKey, readPrincipalLocal, writePrincipalLocal } from "@/lib/principal-storage";
import {
  BEFORE_FAMILY_CHANGE,
  changeFamilyPrincipal, recoveryPrincipal, recoveryPrincipalVersion, updateRecoveryPrincipal,
} from "@/lib/recovery-principal";
import { readWorkspaceDraft, saveWorkspaceDraft, type WorkspaceDraft } from "@/lib/workspace-drafts";
import { apiFetch } from "@/shared/api/client";

vi.mock("@/lib/answer-drafts", () => ({ readAnswerDraft: vi.fn(), saveAnswerDraft: vi.fn() }));
vi.mock("@/shared/api/client", () => ({ apiFetch: vi.fn(), apiUrl: (url: string) => url }));
const request = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/typed-client", () => ({ apiRequest: request }));
vi.mock("@/lib/api", () => ({ setRuntimeAuthEnabled: vi.fn() }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

const a = "fp_abcd0001";
const b = "fp_abcd0002";
const select = (user_id: string) => updateRecoveryPrincipal({
  enabled: false, authenticated: true, user_id, active_family_profile_id: user_id,
});
const workspace = (id: string) => history.replaceState(null, "", "/chat?dt_workspace=" + id);
const draft = (text: string): WorkspaceDraft => ({ text, attachments: [{ filename: text + ".txt" }] });
const row = (typed: string): AnswerDraft => ({
  scope: "quiz", key: "q1", payload: { typed }, status: "", updated_at: 3,
});
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

// IndexedDB opens and transactions finish asynchronously, with separate
// checkpoints so a profile can change after open but before a read receipt.
function draftDatabase() {
  const rows = new Map<string, WorkspaceDraft>();
  const open = vi.fn(() => {
    const request = {
      result: {
        close: vi.fn(),
        transaction() {
          const tx = {
            objectStore: () => ({
              get: (key: string) => ({ result: rows.get(key) }),
              put: (value: WorkspaceDraft, key: string) => rows.set(key, value),
              delete: (key: string) => rows.delete(key),
            }),
            oncomplete: () => {},
          };
          queueMicrotask(() => tx.oncomplete());
          return tx;
        },
      },
      onsuccess: () => {},
    };
    queueMicrotask(() => request.onsuccess());
    return request;
  });
  vi.stubGlobal("indexedDB", { open });
  return { rows, open };
}

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  workspace("math");
  updateRecoveryPrincipal(null);
  vi.mocked(readAnswerDraft).mockRejectedValue(new Error("offline"));
});

afterEach(() => {
  cleanup();
  updateRecoveryPrincipal(null);
  vi.unstubAllGlobals();
  history.replaceState(null, "", "/");
});

it("keeps legacy single-user data unclaimed and pauses recovery while identity is unresolved", async () => {
  const { open } = draftDatabase();
  localStorage.setItem("dt:draft-owner", a);
  localStorage.setItem("dt.sync.captureCursor.v1::single-user", "91");
  localStorage.setItem("dt.sync.pocketOutbox.v1", JSON.stringify([{ id: "legacy" }]));
  updateRecoveryPrincipal({ enabled: false, authenticated: true });
  const restore = vi.fn();
  const hook = renderHook(() => useAnswerDraft("quiz", "q1", restore));
  expect(hook.result.current.controller).toBeNull();
  expect(principalStorageKey("draft")).toBeNull();
  expect(readAnswerDraft).not.toHaveBeenCalled();
  writeCaptureCursor(80);
  writePocketOutbox([{ id: "ignored" }]);
  await saveWorkspaceDraft(draft("unverified"));
  expect(await readWorkspaceDraft()).toBeUndefined();
  expect(open).not.toHaveBeenCalled();
  await expect(runUnifiedDeltaSync({})).rejects.toMatchObject({ name: "AbortError" });
  expect(apiFetch).not.toHaveBeenCalled();
  hook.unmount();
  for (const owner of [a, b, "local-admin"]) {
    select(owner);
    expect(readPocketOutbox()).toEqual([]);
    expect(readCaptureCursor()).toBe(0);
  }
  expect(localStorage.getItem("dt.sync.captureCursor.v1::single-user")).toBe("91");
  expect(JSON.parse(localStorage.getItem("dt.sync.pocketOutbox.v1")!)).toEqual([{ id: "legacy" }]);
});

it("partitions cursor, outbox, local preferences and attachment drafts by mode, member and workspace", async () => {
  const { rows } = draftDatabase();
  for (const [owner, space, n] of [[a, "math", 1], [b, "math", 2], [a, "art", 3]] as const) {
    select(owner);
    workspace(space);
    expect(readCaptureCursor()).toBe(0);
    expect(readPocketOutbox()).toEqual([]);
    expect(readPrincipalLocal("key")).toBeNull();
    expect(await readWorkspaceDraft()).toBeUndefined();
    writeCaptureCursor(n);
    writePocketOutbox([{ id: String(n) }]);
    writePrincipalLocal("key", String(n));
    await saveWorkspaceDraft(draft(String(n)));
  }
  expect(rows.size).toBe(3);
  workspace("math");
  updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: a });
  expect(readCaptureCursor()).toBe(0);
  expect(await readWorkspaceDraft()).toBeUndefined();
  for (const [owner, n] of [[b, 2], [a, 1]] as const) {
    select(owner);
    expect(readCaptureCursor()).toBe(n);
    expect(readPocketOutbox()).toEqual([{ id: String(n) }]);
    expect(readPrincipalLocal("key")).toBe(String(n));
    expect(await readWorkspaceDraft()).toEqual(draft(String(n)));
  }
});

it("recovers only the current member's offline answer for the same workspace and question", async () => {
  select(a);
  const restore = vi.fn();
  const hook = renderHook(() => useAnswerDraft("quiz", "q1", restore));
  const original = hook.result.current.controller!;
  await act(async () => original.update({ typed: "from A" }));
  await act(async () => select(b));
  expect(restore).toHaveBeenLastCalledWith({});
  expect(hook.result.current.state.payload).toBeNull();
  await act(async () => hook.result.current.controller!.update({ typed: "from B" }));
  await act(async () => select(a));
  expect(restore).toHaveBeenLastCalledWith({ typed: "from A" });
  original.update({ typed: "stale A" });
  original.restoreServer();
  original.complete();
  await act(async () => select(b));
  expect(restore).toHaveBeenLastCalledWith({ typed: "from B" });
  await act(async () => select(a));
  expect(restore).toHaveBeenLastCalledWith({ typed: "from A" });
  expect(saveAnswerDraft).not.toHaveBeenCalled();
});

it("drops a late read and sync response even if A returns before React renders B", async () => {
  select(a);
  const answer = deferred<AnswerDraft>();
  const response = deferred<Response>();
  vi.mocked(readAnswerDraft).mockReturnValueOnce(answer.promise);
  vi.mocked(apiFetch).mockReturnValueOnce(response.promise);
  const restore = vi.fn();
  const hook = renderHook(() => useAnswerDraft("quiz", "q1", restore));
  const prior = hook.result.current.controller;
  const sync = runUnifiedDeltaSync({}).then((result) => writeCaptureCursor(result.captures.lamport_hwm));
  await act(async () => { select(b); select(a); });
  expect(hook.result.current.controller).not.toBe(prior);
  await act(async () => answer.resolve(row("retired")));
  response.resolve(new Response(JSON.stringify({ captures: { lamport_hwm: 999 } })));
  await expect(sync).rejects.toMatchObject({ name: "AbortError" });
  expect(restore).not.toHaveBeenCalledWith({ typed: "retired" });
  expect(readCaptureCursor()).toBe(0);
});

it("ignores a late PUT receipt without clearing the newer local copy", async () => {
  select(a);
  vi.mocked(readAnswerDraft).mockResolvedValueOnce(null);
  const receipt = deferred<AnswerDraft>();
  vi.mocked(saveAnswerDraft).mockReturnValueOnce(receipt.promise);
  const restore = vi.fn();
  const hook = renderHook(() => useAnswerDraft("quiz", "q1", restore));
  await act(async () => {});
  const prior = hook.result.current.controller!;
  let pending!: Promise<void>;
  act(() => { prior.update({ typed: "one" }); pending = prior.flush(); });
  expect(saveAnswerDraft).toHaveBeenCalledTimes(1);
  await act(async () => { select(b); select(a); });
  act(() => hook.result.current.controller!.update({ typed: "two" }));
  receipt.resolve(row("one"));
  await pending;
  await act(async () => { select(b); select(a); });
  expect(restore).toHaveBeenLastCalledWith({ typed: "two" });
  expect(prior.getSnapshot().phase).not.toBe("saved");
});

it("waits for the draft queue and stays paused on a lost switch response", async () => {
  const { rows } = draftDatabase();
  select(a);
  const version = recoveryPrincipalVersion();
  const pending = deferred<void>();
  const refresh = vi.fn();
  window.addEventListener(BEFORE_FAMILY_CHANGE, (event) => {
    (event as CustomEvent<Promise<void>[]>).detail.push(pending.promise);
  }, { once: true });
  const change = vi.fn(async () => {
    expect(recoveryPrincipal()).toBeNull();
    select(a); // status request started before the switch
    writeCaptureCursor(999);
    await saveWorkspaceDraft(draft("stale"));
    throw new Error("offline");
  });
  const switching = changeFamilyPrincipal(change, refresh);
  expect(change).not.toHaveBeenCalled();
  pending.resolve();
  await expect(switching).rejects.toThrow("offline");
  expect(refresh).toHaveBeenCalledOnce();
  expect(recoveryPrincipalVersion()).toBeGreaterThan(version);
  expect(recoveryPrincipal()).toBeNull();
  expect(rows.size).toBe(0);
  select(b);
  expect(readCaptureCursor()).toBe(0);
  expect(await readWorkspaceDraft()).toBeUndefined();
});

it("abandons a queued IndexedDB write and restore across A to B to A", async () => {
  draftDatabase();
  select(a);
  await saveWorkspaceDraft(draft("original"));
  const stale = readWorkspaceDraft();
  const write = saveWorkspaceDraft(draft("late"));
  select(b);
  select(a);
  expect(await stale).toBeUndefined();
  await write;
  expect(await readWorkspaceDraft()).toEqual(draft("original"));
});

it("offers explicit reselection for a retired cookie even when only the primary remains", async () => {
  invalidateAuthStatusCache();
  const family_profiles = [{
    id: "local-admin", name: "Default", grade_band: "", avatar_color: "sage", is_default: true,
  }];
  request.mockResolvedValueOnce({
    enabled: false, authenticated: false, family_profiles, active_family_profile_id: null,
  }).mockResolvedValueOnce({
    enabled: false, authenticated: true, family_profiles, user_id: "local-admin",
    active_family_profile_id: "local-admin",
  });
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(JSON.stringify({ ok: true })));
  render(<FamilyProfileSwitcher />);
  const trigger = await screen.findByTestId("family-profile-switcher-trigger");
  expect(trigger.textContent).not.toContain("Default");
  expect(recoveryPrincipal()).toBeNull();
  fireEvent.click(trigger);
  const primary = screen.getByTestId("family-profile-option-local-admin");
  expect(primary.getAttribute("aria-checked")).toBe("false");
  fireEvent.click(primary);
  await waitFor(() => expect(recoveryPrincipal()).toBe("local:local-admin"));
  expect(apiFetch).toHaveBeenCalledTimes(1);
  expect(request).toHaveBeenCalledTimes(2);
});
