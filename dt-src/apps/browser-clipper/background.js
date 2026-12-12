/**
 * Lucern · 澄灯 MV3 Clipper Service Worker (R91 · RT-03 + WP-04).
 *
 * Guarantees:
 * - Sends write-only clips exclusively to a loopback Lucern backend (`/api/clipper/ingest`)
 *   authenticated via a revocable `dt_clip_...` bearer token.
 * - Dynamically discovers Desktop Electron ports (`18801..18810`) & default backend (`8001`).
 * - Buffers clips in an offline retry queue (`lucernOfflineQueue`, capped at 100 items) when
 *   Lucern Desktop/Server is closed, and flushes them automatically once reachable.
 */

const DEFAULT_SERVER = "http://127.0.0.1:8001";
const CANDIDATE_PORTS = [18801, 18802, 18803, 18804, 18805, 18806, 18807, 18808, 18809, 18810, 8001];
const MAX_OFFLINE_QUEUE = 100;
const PROBE_TIMEOUT_MS = 650;

function isLoopbackServerUrl(raw) {
  try {
    const parsed = new URL(raw);
    const host = parsed.hostname.toLowerCase();
    return (
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      (host === "127.0.0.1" || host === "localhost" || host === "[::1]")
    );
  } catch {
    return false;
  }
}

async function probeLucernOrigin(origin, fetchImpl = fetch) {
  if (!isLoopbackServerUrl(origin)) return false;
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS) : null;
  try {
    const res = await fetchImpl(`${origin.replace(/\/+$/, "")}/health/live`, {
      method: "GET",
      signal: controller ? controller.signal : undefined,
    });
    return Boolean(res && res.ok);
  } catch {
    return false;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function discoverLocalLucernServer(preferredUrl = "", fetchImpl = fetch) {
  const candidates = [];
  const cleanPref = String(preferredUrl || "").trim().replace(/\/+$/, "");
  if (cleanPref && isLoopbackServerUrl(cleanPref)) {
    candidates.push(cleanPref);
  }
  for (const port of CANDIDATE_PORTS) {
    const url = `http://127.0.0.1:${port}`;
    if (!candidates.includes(url)) {
      candidates.push(url);
    }
  }
  for (const candidate of candidates) {
    if (await probeLucernOrigin(candidate, fetchImpl)) {
      return candidate;
    }
  }
  return null;
}

const POST_TIMEOUT_MS = 10000;
const writes = new WeakMap();
const flights = new WeakMap();

// The MV3 service worker is the only writer. Serialize storage, never network I/O.
// operation_id is also the immutable local queue key, including for legacy clips.
function withQueue(storage, mutate) {
  const task = (writes.get(storage) || Promise.resolve()).then(async () => {
    const { lucernOfflineQueue: pending = [], lucernFailedClips: failed = [] } =
      await storage.get(["lucernOfflineQueue", "lucernFailedClips"]);
    const ids = new Set();
    let dirty = false;
    const migrate = (item) => {
      if (!item || typeof item !== "object") throw new Error("Invalid stored clip.");
      const id = item.operation_id || crypto.randomUUID();
      if (ids.has(id)) throw new Error("Duplicate clip identity. Queue was not changed.");
      ids.add(id);
      if (!item.operation_id) dirty = true;
      return { ...item, operation_id: id };
    };
    const state = { pending: pending.map(migrate), failed: failed.map(migrate) };
    const result = mutate(state, () => { dirty = true; });
    if (dirty) {
      await storage.set({ lucernOfflineQueue: state.pending, lucernFailedClips: state.failed });
    }
    return result;
  });
  writes.set(storage, task.catch(() => {}));
  return task;
}

function counts({ pending, failed }) {
  return { remaining: pending.length, failedCount: failed.length, count: pending.length + failed.length };
}

function queueStatus(storage = chrome.storage.local) {
  return withQueue(storage, state => ({ ...counts(state), failed: state.failed }));
}

function enqueueOfflineClip(payload, storage = chrome.storage.local, editId) {
  return withQueue(storage, (state, changed) => {
    if (editId) {
      const index = state.failed.findIndex(item => item.operation_id === editId);
      if (index < 0) return { error: "This failed clip has already been changed." };
      state.failed.splice(index, 1);
    } else if (state.pending.length + state.failed.length >= MAX_OFFLINE_QUEUE) {
      return { ...counts(state), full: true, error: "Queue full (100). Sync or remove a failed clip, then retry this draft." };
    }
    // A new click or an explicit edit is a new operation. Retries retain the ID.
    const entry = { ...payload, operation_id: crypto.randomUUID(), queuedAt: Date.now() };
    state.pending.push(entry);
    changed();
    return { entry, ...counts(state) };
  });
}

function deleteFailedClip(id, storage = chrome.storage.local) {
  return withQueue(storage, (state, changed) => {
    const index = state.failed.findIndex(item => item.operation_id === id);
    if (index < 0) return { ok: false, error: "Failed clip not found." };
    state.failed.splice(index, 1);
    changed();
    return { ok: true, ...counts(state) };
  });
}

async function postSingleClip(serverUrl, token, payload, fetchImpl = fetch, timeout = POST_TIMEOUT_MS) {
  if (!isLoopbackServerUrl(serverUrl)) throw new Error("Local Lucern server required.");
  const controller = new AbortController();
  let timer;
  const deadline = new Promise(resolve => {
    timer = setTimeout(() => {
      resolve({ ok: false, error: "Request timed out. Clip kept for retry." });
      controller.abort();
    }, timeout);
  });
  const request = async () => {
    const res = await fetchImpl(`${serverUrl.replace(/\/+$/, "")}/api/clipper/ingest`, {
      method: "POST", redirect: "error", signal: controller.signal,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        operation_id: payload.operation_id, url: payload.url || "", title: payload.title || "",
        excerpt: payload.excerpt || "", tags: Array.isArray(payload.tags) ? payload.tags : [],
      }),
    });
    if (!res.ok) return { ok: false, httpStatus: res.status, error: `HTTP ${res.status}` };
    const data = await res.json().catch(() => null);
    if (data?.ok !== true || typeof data.capture_id !== "string" || !data.capture_id.trim()) {
      return { ok: false, error: "Missing capture receipt. Clip kept for retry." };
    }
    return { ok: true, data };
  };
  try {
    return await Promise.race([request(), deadline]);
  } finally {
    clearTimeout(timer);
  }
}

function flushOfflineQueue(serverUrl, token, storage = chrome.storage.local, fetchImpl = fetch, priorityId) {
  const active = flights.get(storage);
  if (active) return active;
  const task = drainQueue(serverUrl, token, storage, fetchImpl, priorityId)
    .finally(() => flights.delete(storage));
  flights.set(storage, task);
  return task;
}

async function drainQueue(serverUrl, token, storage, fetchImpl, priorityId) {
  const batch = await withQueue(storage, state => state.pending);
  if (priorityId) batch.sort((a, b) => Number(b.operation_id === priorityId) - Number(a.operation_id === priorityId));
  let flushed = 0;
  let receipt;
  let discovered = false;
  let error = "";
  for (const entry of batch) {
    let result;
    try {
      result = await postSingleClip(serverUrl, token, entry, fetchImpl);
    } catch {
      // A dropped response can also mean the POST committed. Reuse its ID.
      const target = !discovered && await discoverLocalLucernServer(serverUrl, fetchImpl);
      if (target) {
        discovered = true;
        serverUrl = target;
        await storage.set({ lucernServerUrl: target });
        result = await postSingleClip(target, token, entry, fetchImpl).catch(() => null);
      }
    }
    const status = result?.httpStatus;
    const permanent = status >= 400 && status < 500 && ![401, 403, 408, 425, 429].includes(status);
    if (!result?.ok && !permanent) {
      error = result?.error || "Lucern offline. Clip saved locally for retry.";
      break;
    }
    await withQueue(storage, (state, changed) => {
      const index = state.pending.findIndex(item => item.operation_id === entry.operation_id);
      if (index < 0) return;
      const [current] = state.pending.splice(index, 1);
      if (permanent) state.failed.push({ ...current, httpStatus: status });
      changed();
    });
    if (permanent) {
      error = `HTTP ${status}. Review the failed clips below.`;
    } else {
      flushed++;
      if (entry.operation_id === priorityId) receipt = result.data;
    }
  }
  const summary = await withQueue(storage, counts);
  return { ...summary, ok: !summary.count, serverUrl, discovered, flushed, receipt,
    error: error || (summary.failedCount ? "Review failed clips." : summary.remaining ? "New clips are pending." : "") };
}

async function sendClipToLucern(payload, storage = chrome.storage.local, fetchImpl = fetch, editId) {
  const stored = await storage.get(["lucernServerUrl", "lucernClipToken"]);
  const serverUrl = (stored.lucernServerUrl || DEFAULT_SERVER).replace(/\/+$/, "");
  const token = String(stored.lucernClipToken || "").trim();
  if (!isLoopbackServerUrl(serverUrl)) return { ok: false, error: "Local Lucern server required." };
  if (!token.startsWith("dt_clip_")) return { ok: false, error: "Configure your dt_clip_... token first." };

  const queued = await enqueueOfflineClip(payload, storage, editId);
  if (!queued.entry) {
    // A popup can be dismissed while the service worker is checking capacity.
    if (queued.full) await storage.set({ lucernClipDraft: payload });
    return { ok: false, ...queued };
  }
  if (flights.has(storage)) {
    return { ok: false, queued: true, queuedCount: queued.remaining, failedCount: queued.failedCount,
      error: "Sync in progress. New clip saved locally for the next sync." };
  }
  const result = await flushOfflineQueue(serverUrl, token, storage, fetchImpl, queued.entry.operation_id);
  const acknowledged = Boolean(result.receipt);
  const failed = !acknowledged && await withQueue(storage, state =>
    state.failed.some(item => item.operation_id === queued.entry.operation_id));
  return { ...result, ok: acknowledged, data: result.receipt, queued: !acknowledged && !failed,
    failed, queuedCount: result.remaining, flushed: result.flushed - Number(acknowledged) };
}

let manualFlight;
function manualFlush() {
  manualFlight ??= discoverAndFlush().finally(() => { manualFlight = null; });
  return manualFlight;
}

async function discoverAndFlush() {
  const stored = await chrome.storage.local.get(["lucernServerUrl", "lucernClipToken"]);
  const token = String(stored.lucernClipToken || "").trim();
  if (!token.startsWith("dt_clip_")) return { ok: false, error: "Configure your dt_clip_... token first." };
  const server = stored.lucernServerUrl || DEFAULT_SERVER;
  const target = await discoverLocalLucernServer(server) || server;
  if (!isLoopbackServerUrl(target)) return { ok: false, error: "Local Lucern server required." };
  await chrome.storage.local.set({ lucernServerUrl: target });
  return flushOfflineQueue(target, token);
}

if (typeof chrome !== "undefined" && chrome.runtime?.onMessage) {
  const actions = new Map([
    ["LUCERN_CLIP_INGEST", message => sendClipToLucern(message.payload, chrome.storage.local, fetch, message.editId)],
    ["LUCERN_CLIP_DISCOVER", async () => {
      const stored = await chrome.storage.local.get(["lucernServerUrl"]);
      const serverUrl = await discoverLocalLucernServer(stored.lucernServerUrl || DEFAULT_SERVER);
      if (!serverUrl) return { ok: false, error: "No local Lucern server responded." };
      await chrome.storage.local.set({ lucernServerUrl: serverUrl });
      return { ok: true, serverUrl };
    }],
    ["LUCERN_CLIP_QUEUE_STATUS", async () => ({ ok: true, ...await queueStatus() })],
    ["LUCERN_CLIP_DELETE_FAILED", message => deleteFailedClip(message.id)],
    ["LUCERN_CLIP_FLUSH_QUEUE", manualFlush],
  ]);
  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    const handle = actions.get(message?.type);
    if (!handle) return false;
    Promise.resolve().then(() => handle(message)).catch(() => ({
      ok: false, error: "Clip storage or sync failed. Check the queue before retrying.",
    })).then(sendResponse);
    return true;
  });
}

globalThis.__LUCERN_CLIPPER_INTERNALS = {
  CANDIDATE_PORTS, isLoopbackServerUrl, discoverLocalLucernServer, sendClipToLucern,
  flushOfflineQueue, enqueueOfflineClip, queueStatus, postSingleClip, deleteFailedClip,
};
