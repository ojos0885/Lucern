import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PocketCaptureStudio } from "@/components/pocket/PocketCaptureStudio";
import {
  acknowledgePocketReviews, enqueuePocketReview, flushPocketQueue, pocketPartition,
  PocketQueueFull, readPocketQueue, type OfflineRevlogEntry, type PocketScope,
} from "@/lib/pocket-review-queue";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
  auth: { userId: "alice", enabled: true, authenticated: true, statusAvailable: true,
    loading: false, activeFamilyProfileId: null as string | null },
  workspace: "math",
}));

vi.mock("@/hooks/useAuthStatus", () => ({ useAuthStatus: () => mocks.auth }));
vi.mock("@/lib/auth", () => ({
  AUTH_STATUS_UPDATED_EVENT: "auth-change", cachedAuthStatusSnapshot: () => null,
}));
vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => mocks.workspace, workspaceIdOf: () => mocks.workspace,
}));
vi.mock("@/shared/api/typed-client", () => ({ apiRequest: mocks.request }));
vi.mock("@/lib/deterministic-sync", () => ({ createPocketCapture: vi.fn(), uploadSyncBlob: vi.fn() }));
vi.mock("@/lib/practice-api", () => ({
  getPracticeQueue: async () => [1, 2].map(id => ({
    entry: { id, question: "Card " + id, sync_key: "shared-key-" + id },
  })),
  getPracticeReference: async () => ({ correct_answer: "answer" }),
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

const alice: PocketScope = { auth_mode: "authenticated", owner_id: "alice", workspace_id: "math" };
const bob = { ...alice, owner_id: "bob" };
const row = (id: string, scope = alice): OfflineRevlogEntry => ({
  request_id: id, entry_id: 1, rating: "good", reviewed_at: 100, answer: "", outcome_json: "{}", scope,
});
const ids = async (scope = alice) => (await readPocketQueue(scope)).items.map(item => item.request_id);
const ready = () => true;

function signal<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(r => { resolve = r; });
  return { resolve, promise };
}

// jsdom has no IndexedDB. Model request success separately from transaction
// completion. Writes remain private until commit, including the abort-after-put case.
function database() {
  type Record = { partition: string; request_id: string; item: OfflineRevlogEntry };
  const rows = new Map<string, Record>();
  const key = (partition: string, id: string) => JSON.stringify([partition, id]);
  const faults = { abort: false, legacyCount: 0, writes: 0, deletes: [] as string[] };
  const seed = (item: OfflineRevlogEntry) => {
    const partition = pocketPartition(item.scope);
    rows.set(key(partition, item.request_id), { partition, request_id: item.request_id, item });
  };
  let tail = Promise.resolve();
  const db = {
    objectStoreNames: { contains: () => true },
    close: vi.fn(),
    transaction(_names: string[], mode: string) {
      const work = new Map<string, Record>();
      let aborted = false;
      const req = { result: [] as Record[], onsuccess: () => {} };
      const store = {
        index: () => ({
          getAll: (partition: string) => {
            tail = tail.then(() => {
              rows.forEach((value, name) => work.set(name, value));
              req.result = [...work.values()].filter(value => value.partition === partition);
              req.onsuccess();
              if (aborted || (faults.abort && mode === "readwrite")) {
                tx.onerror();
                tx.onabort();
              } else {
                if (mode === "readwrite") {
                  rows.clear();
                  work.forEach((value, name) => rows.set(name, value));
                }
                tx.oncomplete();
              }
            });
            return req;
          },
        }),
        put: (value: Record) => {
          faults.writes++;
          work.set(key(value.partition, value.request_id), value);
        },
        delete: ([partition, id]: [string, string]) => {
          faults.deletes.push(id);
          work.delete(key(partition, id));
        },
        count: () => ({ result: faults.legacyCount }),
      };
      const tx = {
        objectStore: () => store, abort: () => { aborted = true; },
        oncomplete: () => {}, onabort: () => {}, onerror: () => {},
      };
      return tx;
    },
  };
  vi.stubGlobal("indexedDB", {
    open: () => {
      const request = { result: db, onsuccess: () => {} };
      queueMicrotask(() => request.onsuccess());
      return request;
    },
  });
  return { rows, seed, faults };
}

function noLocalWrites() {
  vi.spyOn(window.localStorage, "setItem").mockImplementation(() => {
    throw new DOMException("full", "QuotaExceededError");
  });
}

async function grade() {
  fireEvent.click(screen.getByTestId("pocket-tab-flashcards"));
  await screen.findByText("Card 1");
  fireEvent.click(screen.getByTestId("pocket-flashcard-flip-btn"));
  fireEvent.click(await screen.findByTestId("pocket-grade-good"));
}

async function online() {
  await act(async () => { window.dispatchEvent(new Event("online")); });
}

beforeEach(() => {
  window.localStorage.clear();
  mocks.request.mockReset();
  Object.assign(mocks.auth, { userId: "alice", enabled: true, authenticated: true,
    activeFamilyProfileId: null, statusAvailable: true });
  mocks.workspace = "math";
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "locks");
});

describe("Pocket scoped transaction invariants", () => {
  it("takes single flight before the first read and only removes sent, confirmed IDs", async () => {
    const { faults } = database();
    await enqueuePocketReview(row("A"));
    const response = signal<string[]>();
    const send = vi.fn(() => response.promise);
    const first = flushPocketQueue(alice, ready, send);
    const concurrent = flushPocketQueue(alice, ready, send);
    await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
    await enqueuePocketReview(row("B"));
    response.resolve(["A", "B", "unrelated"]);
    await Promise.all([first, concurrent]);
    expect(faults.deletes).toEqual(["A"]);
    expect(await ids()).toEqual(["B"]);
    expect(faults.writes).toBe(2);
  });

  it("separate tabs use a shared send lock without holding the enqueue lock during HTTP", async () => {
    database();
    const held = new Set<string>();
    type Task = (lock: object | null) => Promise<unknown>;
    Object.defineProperty(navigator, "locks", { configurable: true, value: {
      async request(name: string, opts: Task | { ifAvailable: boolean }, task?: Task) {
        const run = typeof opts === "function" ? opts : task!;
        if (held.has(name)) return run(null);
        held.add(name);
        try { return await run({}); } finally { held.delete(name); }
      },
    } });
    vi.resetModules();
    const tab2 = await import("@/lib/pocket-review-queue");
    await enqueuePocketReview(row("A"));
    const reply = signal<string[]>();
    const send = vi.fn(() => reply.promise);
    const first = flushPocketQueue(alice, ready, send);
    await waitFor(() => expect(send).toHaveBeenCalledOnce());
    const other = tab2.flushPocketQueue(alice, ready, send);
    await tab2.enqueuePocketReview(row("B"));
    reply.resolve(["A"]);
    await Promise.all([first, other]);
    expect(send).toHaveBeenCalledOnce();
    expect(await ids()).toEqual(["B"]);
    expect((await tab2.readPocketQueue(alice)).items).toEqual([row("B")]);
  });

  it("unions complementary replicas by ID, then ACKs only that partition", async () => {
    await enqueuePocketReview(row("local"));
    const { seed } = database();
    seed(row("idb"));
    seed(row("local"));
    seed(row("local", bob));
    expect(await ids()).toEqual(["idb", "local"]);
    await acknowledgePocketReviews(alice, [row("local")], ["local", "idb"]);
    expect(await ids()).toEqual(["idb"]);
    expect(await ids(bob)).toEqual(["local"]);
  });

  it("retains the first 500 and refuses 501, including simultaneous last-slot writes", async () => {
    const { seed, rows } = database();
    for (let i = 0; i < 499; i++) seed(row("r" + i));
    expect(await ids()).toHaveLength(499);
    const results = await Promise.allSettled([enqueuePocketReview(row("500")), enqueuePocketReview(row("501"))]);
    expect(results.filter(r => r.status === "fulfilled")).toHaveLength(1);
    expect(results.find(r => r.status === "rejected")?.reason).toBeInstanceOf(PocketQueueFull);
    expect(rows.size).toBe(500);
    expect(await ids()).toContain("r0");
    const previous = await ids();
    await expect(enqueuePocketReview(row("extra"))).rejects.toThrow(PocketQueueFull);
    expect(await ids()).toEqual(previous);
    render(<PocketCaptureStudio />);
    await grade();
    expect(await screen.findByRole("alert")).toHaveTextContent("pocket.queueFull");
    expect(screen.getByText("Card 1")).toBeInTheDocument();
    expect(mocks.request).not.toHaveBeenCalled();
  });

  it("only a committed replica counts, including IDB abort after put", async () => {
    const { faults, rows } = database();
    faults.abort = true;
    await enqueuePocketReview(row("local-only"));
    expect(rows.size).toBe(0);
    faults.abort = false;
    noLocalWrites();
    await enqueuePocketReview(row("idb-only"));
    expect(rows.size).toBe(1);
    expect(await ids()).toEqual(["idb-only", "local-only"]);
  });

  it("does not advance or claim a saved grade on quota failure plus transaction abort", async () => {
    const { faults, rows } = database();
    faults.abort = true;
    noLocalWrites();
    render(<PocketCaptureStudio />);
    await grade();
    expect(await screen.findByRole("alert")).toHaveTextContent("pocket.queueStorageError");
    expect(faults.writes).toBe(1);
    expect(rows.size).toBe(0);
    expect(screen.getByText("Card 1")).toBeInTheDocument();
    expect(screen.queryByTestId("pocket-offline-queue-banner")).toBeNull();
    expect(mocks.request).not.toHaveBeenCalled();
  });

  it("survives a lost ACK and ignores the same request_id in another workspace", async () => {
    database();
    const scope = { ...alice, workspace_id: "science" };
    await enqueuePocketReview(row("A"));
    await enqueuePocketReview(row("A", scope));
    let active = true;
    const reply = signal<string[]>();
    const send = vi.fn(() => reply.promise);
    const flight = flushPocketQueue(alice, () => active, send);
    await waitFor(() => expect(send).toHaveBeenCalledOnce());
    active = false;
    reply.resolve(["A"]);
    await flight;
    expect(await ids()).toEqual(["A"]);
    await flushPocketQueue(alice, ready, async () => ["A"]);
    expect(await ids()).toEqual([]);
    expect(await ids(scope)).toEqual(["A"]);
  });

  it("A offline → B online → another workspace → A online sends only the original scoped grade", async () => {
    database();
    const network = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const view = render(<PocketCaptureStudio />);
    await grade();
    expect(await screen.findByText("Card 2")).toBeInTheDocument();
    const [id] = await ids();
    expect(id).toMatch(/^pocket:/);
    network.mockReturnValue(true);
    mocks.auth.userId = "bob";
    view.rerender(<PocketCaptureStudio />);
    await online();
    expect(mocks.request).not.toHaveBeenCalled();
    expect(screen.queryByText("Card 2")).toBeNull();
    mocks.auth.userId = "alice";
    mocks.workspace = "science";
    view.rerender(<PocketCaptureStudio />);
    await online();
    expect(mocks.request).not.toHaveBeenCalled();
    mocks.workspace = "math";
    mocks.request.mockResolvedValue({ fsrs_and_meta: { revlog_acked_ids: [id] } });
    view.rerender(<PocketCaptureStudio />);
    await online();
    expect(mocks.request).toHaveBeenCalledOnce();
    expect(mocks.request.mock.calls[0][2]).toMatchObject({
      workspaceId: "math", body: { scope: alice, fsrs_revlog: [{ request_id: id, scope: alice }] },
    });
    expect(await ids()).toEqual([]);
  });

  it("separates a passwordless family member from an authenticated namesake and local admin", async () => {
    const child = { ...alice, auth_mode: "local" as const, owner_id: "fp_child123" };
    await enqueuePocketReview(row("child", child));
    mocks.auth.userId = child.owner_id;
    const view = render(<PocketCaptureStudio />);
    await online();
    mocks.auth.enabled = false;
    mocks.auth.userId = "local-admin";
    mocks.auth.activeFamilyProfileId = "local-admin";
    view.rerender(<PocketCaptureStudio />);
    await online();
    expect(mocks.request).not.toHaveBeenCalled();
    mocks.auth.activeFamilyProfileId = child.owner_id;
    mocks.request.mockResolvedValue({ fsrs_and_meta: { revlog_acked_ids: ["child"] } });
    view.rerender(<PocketCaptureStudio />);
    await online();
    expect(mocks.request).toHaveBeenCalledOnce();
    expect(mocks.request.mock.calls[0][2].body.scope).toEqual(child);
    expect(await ids(child)).toEqual([]);
  });

  it("rejects an ambiguous grade instead of acknowledging either divergent replica", async () => {
    await enqueuePocketReview(row("conflict"));
    const { seed } = database();
    seed({ ...row("conflict"), rating: "again" });
    const send = vi.fn();
    await expect(flushPocketQueue(alice, ready, send)).rejects.toThrow();
    expect(send).not.toHaveBeenCalled();
  });

  it("retains an IDB-only record when the ACK transaction aborts, and retries the same ID", async () => {
    const { seed, faults } = database();
    seed(row("idb"));
    faults.abort = true;
    await expect(flushPocketQueue(alice, ready, async () => ["idb"])).rejects.toThrow();
    expect(await ids()).toEqual(["idb"]);
    faults.abort = false;
    const sent = vi.fn(async () => ["idb"]);
    await flushPocketQueue(alice, ready, sent);
    expect(sent).toHaveBeenCalledWith([row("idb")]);
    expect(await ids()).toEqual([]);
  });

  it("does not send or remove data while identity is unknown or invalidated", async () => {
    await enqueuePocketReview(row("A"));
    mocks.auth.statusAvailable = false;
    const view = render(<PocketCaptureStudio />);
    await online();
    expect(mocks.request).not.toHaveBeenCalled();
    mocks.auth.statusAvailable = true;
    view.rerender(<PocketCaptureStudio />);
    await screen.findByTestId("pocket-offline-queue-banner");
    act(() => { window.dispatchEvent(new Event("auth-change")); });
    await online();
    expect(mocks.request).not.toHaveBeenCalled();
    expect(await ids()).toEqual(["A"]);
  });

  it("keeps the 500 existing items if only local storage is available", async () => {
    const prefix = pocketPartition(alice) + ":item:";
    for (let i = 0; i < 499; i++) {
      window.localStorage.setItem(prefix + i, JSON.stringify(row(String(i))));
    }
    await enqueuePocketReview(row("499"));
    await expect(enqueuePocketReview(row("500"))).rejects.toThrow(PocketQueueFull);
    const existing = await ids();
    expect(existing).toHaveLength(500);
    expect(existing).toContain("0");
    expect(existing).not.toContain("500");
  });

  it.each(["local", "idb"])("isolates unowned %s v1 records and never sends them", async source => {
    const { faults } = database();
    const old = "lucern.pocket.offline_revlog.v1";
    if (source === "idb") faults.legacyCount = 1;
    else window.localStorage.setItem(old, JSON.stringify([{ request_id: "legacy", entry_id: 1 }]));
    render(<PocketCaptureStudio />);
    expect(await screen.findByTestId("pocket-unclaimed")).toHaveTextContent("pocket.unclaimedReviews");
    await online();
    expect(mocks.request).not.toHaveBeenCalled();
    if (source === "local") expect(window.localStorage.getItem(old)).toContain("legacy");
    expect(await ids()).toEqual([]);
  });
});
