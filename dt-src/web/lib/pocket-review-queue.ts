import { browserStorage } from "@/shared/storage";

export type PocketScope = Readonly<{
  auth_mode: "local" | "authenticated";
  owner_id: string;
  workspace_id: string;
}>;

export type OfflineRevlogEntry = Readonly<{
  scope: PocketScope;
  request_id: string;
  entry_id: number;
  sync_key?: string;
  rating: "again" | "hard" | "good" | "easy";
  reviewed_at: number;
  answer: string;
  outcome_json: string;
}>;

export type PocketQueue = { items: OfflineRevlogEntry[]; unclaimed: boolean };
type Mutation = { add: OfflineRevlogEntry } | {
  ack: ReadonlySet<string>;
  current: () => boolean;
};
type Stored = { partition: string; request_id: string; item: OfflineRevlogEntry };

const LEGACY = "lucern.pocket.offline_revlog.v1";
const DATABASE = "lucern_pocket_offline_db";
const LEGACY_STORE = "revlog_queue";
const STORE = "revlog_by_scope";
const LIMIT = 500;
export class PocketQueueFull extends Error {}
export class PocketStorageError extends Error {}

export function pocketPartition(scope: PocketScope): string {
  return "lucern.pocket.offline_revlog.v2:" +
    [scope.auth_mode, scope.owner_id, scope.workspace_id].map(encodeURIComponent).join(":");
}

// A compact head receipt for cross-tab storage notifications. This hint never
// supplies items for recovery and cannot remove or overwrite a peer's events.
export const POCKET_OFFLINE_REVLOG_KEY = pocketPartition({
  auth_mode: "local", owner_id: "local", workspace_id: "",
});

function legacyPending(): boolean {
  const raw = browserStorage.readRaw("local", LEGACY);
  if (!raw) return false;
  try {
    const old: unknown = JSON.parse(raw);
    return !Array.isArray(old) || old.length > 0;
  } catch {
    return true;
  }
}

function openQueue(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    let blocked = false;
    try {
      const request = indexedDB.open(DATABASE, 2);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(STORE)) {
          const store = db.createObjectStore(STORE, { keyPath: ["partition", "request_id"] });
          store.createIndex("partition", "partition");
        }
        // Keep v1 intact. No authenticated principal can be inferred from its contents.
      };
      request.onblocked = () => { blocked = true; resolve(null); };
      request.onerror = () => resolve(null);
      request.onsuccess = () => {
        if (blocked) request.result.close();
        else resolve(request.result);
      };
    } catch {
      resolve(null);
    }
  });
}

function sameReview(a: OfflineRevlogEntry, b: OfflineRevlogEntry) {
  return a.request_id === b.request_id && a.entry_id === b.entry_id && a.sync_key === b.sync_key
    && a.rating === b.rating && a.reviewed_at === b.reviewed_at
    && a.answer === b.answer && a.outcome_json === b.outcome_json
    && pocketPartition(a.scope) === pocketPartition(b.scope);
}

function collect(scope: PocketScope, records: Stored[], legacyCount: number) {
  const partition = pocketPartition(scope);
  const prefix = partition + ":item:";
  const entries = new Map<string, OfflineRevlogEntry>();
  const local = new Set<string>();
  const indexed = new Set<string>();
  const key = (id: string) => prefix + encodeURIComponent(id);

  function remember(item: OfflineRevlogEntry, id: string) {
    if (!item?.scope || pocketPartition(item.scope) !== partition ||
        !id || id !== item.request_id || !Number.isSafeInteger(item.entry_id)) {
      throw new PocketStorageError();
    }
    const prior = entries.get(id);
    if (prior && !sameReview(prior, item)) {
      // One operation ID cannot be used to acknowledge two different grades.
      throw new PocketStorageError();
    }
    entries.set(id, item);
  }

  for (const record of records) {
    if (record.partition !== partition) throw new PocketStorageError();
    remember(record.item, record.request_id);
    indexed.add(record.request_id);
  }
  for (const [name, raw] of browserStorage.listRaw("local", prefix)) {
    const item: OfflineRevlogEntry = JSON.parse(raw);
    if (name !== key(item.request_id)) throw new PocketStorageError();
    remember(item, item.request_id);
    local.add(item.request_id);
  }
  return { partition, key, entries, local, indexed, unclaimed: legacyCount > 0 || legacyPending() };
}

function apply(
  scope: PocketScope, records: Stored[], legacyCount: number,
  change?: Mutation, store?: IDBObjectStore,
) {
  const { partition, key, entries, local, indexed, unclaimed } = collect(scope, records, legacyCount);
  let localSaved = false;
  if (change && "add" in change) {
    const item = change.add;
    const id = item.request_id;
    if (!id || pocketPartition(item.scope) !== partition) throw new PocketStorageError();
    const prior = entries.get(id);
    if (prior && !sameReview(prior, item)) throw new PocketStorageError();
    if (!prior && entries.size >= LIMIT) throw new PocketQueueFull();
    const value = JSON.stringify(item);
    localSaved = local.has(id) || (browserStorage.writeRaw("local", key(id), value)
      && browserStorage.readRaw("local", key(id)) === value);
    if (store && !indexed.has(id)) store.put({ partition, request_id: id, item });
    entries.set(id, item);
  } else if (change && "ack" in change) {
    // An account switch can happen while waiting for a cross-tab lock.
    if (!change.current()) throw new PocketStorageError();
    for (const id of change.ack) {
      if (!entries.has(id)) continue;
      if (local.has(id) && !browserStorage.removeRaw("local", key(id))) throw new PocketStorageError();
      if (indexed.has(id)) store?.delete([partition, id]);
      entries.delete(id);
    }
  }
  const items = [...entries.values()].sort((a, b) =>
    a.reviewed_at - b.reviewed_at || a.request_id.localeCompare(b.request_id));
  return { items, unclaimed, localSaved };
}

async function mutate(scope: PocketScope, change?: Mutation): Promise<PocketQueue> {
  const partition = pocketPartition(scope);
  const db = await openQueue();
  let result: ReturnType<typeof apply> | undefined;
  let committed = false;
  try {
    if (db) {
      const legacy = db.objectStoreNames.contains(LEGACY_STORE);
      const names = legacy ? [STORE, LEGACY_STORE] : [STORE];
      await new Promise<void>((resolve, reject) => {
        const tx = db.transaction(names, change ? "readwrite" : "readonly");
        const target = tx.objectStore(STORE);
        const old = legacy ? tx.objectStore(LEGACY_STORE).count() : null;
        const rows = target.index("partition").getAll(partition);
        tx.oncomplete = () => { committed = true; resolve(); };
        tx.onabort = () => reject(new PocketStorageError());
        tx.onerror = () => reject(new PocketStorageError());
        rows.onsuccess = () => {
          try {
            // The count, union and per-key writes run inside the same IDB transaction.
            result = apply(scope, rows.result, old?.result ?? 0, change, target);
          } catch (error) {
            reject(error);
            tx.abort();
          }
        };
      });
    }
  } catch (error) {
    if (error instanceof PocketQueueFull) throw error;
    if (result && change && "ack" in change) throw new PocketStorageError();
    if (!result && !(error instanceof DOMException)) throw error;
  } finally {
    db?.close();
  }

  result ??= apply(scope, [], 0, change);
  if (change && "add" in change && !committed && !result.localSaved) throw new PocketStorageError();
  if (change) {
    if (result.items.length) {
      const head = { request_id: result.items[0].request_id, count: result.items.length };
      browserStorage.writeRaw("local", partition, JSON.stringify([head]));
    } else {
      browserStorage.removeRaw("local", partition);
    }
  }
  return { items: result.items, unclaimed: result.unclaimed };
}

// Web Locks cover the local-only fallback across tabs. IndexedDB independently
// serializes read/write transactions. The per-ID mirror never replaces a peer's data.
function update(scope: PocketScope, change?: Mutation) {
  const task = () => mutate(scope, change);
  return navigator.locks?.request(pocketPartition(scope) + ":write", task) ?? task();
}

export const readPocketQueue = (scope: PocketScope) => update(scope);

export function enqueuePocketReview(item: OfflineRevlogEntry) {
  const copy = Object.freeze({ ...item, scope: Object.freeze({ ...item.scope }) });
  return update(copy.scope, { add: copy });
}

export function acknowledgePocketReviews(
  scope: PocketScope, sent: readonly OfflineRevlogEntry[], ids: readonly string[],
  current: () => boolean = () => true,
) {
  const received = new Set(ids);
  const ack = new Set(sent.filter(item =>
    pocketPartition(item.scope) === pocketPartition(scope) && received.has(item.request_id),
  ).map(item => item.request_id));
  return update(scope, { ack, current });
}

const inFlight = new Set<string>();

export async function flushPocketQueue(
  scope: PocketScope,
  current: () => boolean,
  send: (items: OfflineRevlogEntry[]) => Promise<readonly string[]>,
) {
  const partition = pocketPartition(scope);
  if (inFlight.has(partition)) return;
  inFlight.add(partition);
  const run = async () => {
    if (!current()) return;
    const pending = await readPocketQueue(scope);
    if (!current() || !pending.items.length || navigator.onLine === false) return;
    const sent = pending.items.slice(0, LIMIT);
    const ids = await send(sent);
    if (!current()) return;
    const queue = await acknowledgePocketReviews(scope, sent, ids, current);
    const received = new Set(ids);
    const synced = sent.filter(item => received.has(item.request_id)).length;
    return { queue, synced, partial: synced < sent.length };
  };
  try {
    if (!navigator.locks) return await run();
    return await navigator.locks.request(
      partition + ":send", { ifAvailable: true }, lock => lock ? run() : undefined,
    );
  } finally {
    inFlight.delete(partition);
  }
}
