/**
 * R91 (RT-16 & RT-28): IndexedDB Offline Photo Queue + Ack-Filtered Outbox Pruning.
 *
 * Guarantees:
 * 1. Offline photos are persisted as real binary `Blob`s in IndexedDB (not dropped on
 *    network failure and never stuffed into 5MB `localStorage` as base64).
 * 2. Outbox items are ONLY removed when the server explicitly returns their `id` in
 *    `captures.acked_ids` — eliminating mid-flight race data loss (RT-28).
 */

export interface OfflinePhotoDraft {
  id: string;
  filename: string;
  title: string;
  content: string;
  deviceId: string;
  createdAt: number;
  blob: Blob;
}

const DB_NAME = "lucern_pocket_offline_v1";
const STORE_NAME = "pending_photos";
const memoryFallback = new Map<string, OfflinePhotoDraft>();

function hasIndexedDb(): boolean {
  return typeof indexedDB !== "undefined" && indexedDB !== null;
}

function openPhotoDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("idb_open_failed"));
  });
}

export async function enqueueOfflinePhoto(draft: OfflinePhotoDraft): Promise<void> {
  if (!hasIndexedDb()) {
    memoryFallback.set(draft.id, draft);
    return;
  }
  try {
    const db = await openPhotoDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, "readwrite");
      tx.objectStore(STORE_NAME).put(draft);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error("idb_put_failed"));
    });
    db.close();
  } catch {
    memoryFallback.set(draft.id, draft);
  }
}

export async function listOfflinePhotos(): Promise<OfflinePhotoDraft[]> {
  if (!hasIndexedDb()) {
    return Array.from(memoryFallback.values()).sort((a, b) => a.createdAt - b.createdAt);
  }
  try {
    const db = await openPhotoDb();
    const rows = await new Promise<OfflinePhotoDraft[]>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, "readonly");
      const req = tx.objectStore(STORE_NAME).getAll();
      req.onsuccess = () => resolve((req.result as OfflinePhotoDraft[]) || []);
      req.onerror = () => reject(req.error || new Error("idb_getall_failed"));
    });
    db.close();
    return rows.sort((a, b) => a.createdAt - b.createdAt);
  } catch {
    return Array.from(memoryFallback.values()).sort((a, b) => a.createdAt - b.createdAt);
  }
}

export async function removeOfflinePhoto(id: string): Promise<void> {
  memoryFallback.delete(id);
  if (!hasIndexedDb()) return;
  try {
    const db = await openPhotoDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, "readwrite");
      tx.objectStore(STORE_NAME).delete(id);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error("idb_delete_failed"));
    });
    db.close();
  } catch {
    // ignore cleanup error
  }
}

/**
 * RT-28 Ack-Filtered Outbox Pruning:
 * Keeps every queued capture whose `id` was NOT explicitly confirmed by the server
 * in `ackedIds` (including items enqueued concurrently while a sync request was in flight).
 */
export function pruneAckedOutbox<T extends { id?: string }>(
  currentQueue: readonly T[],
  ackedIds: readonly string[],
): T[] {
  if (!ackedIds.length) return [...currentQueue];
  const ackSet = new Set(ackedIds);
  return currentQueue.filter((item) => !item.id || !ackSet.has(item.id));
}
