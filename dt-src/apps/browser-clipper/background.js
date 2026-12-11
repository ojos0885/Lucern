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

async function readOfflineQueue(storage = chrome.storage.local) {
  const data = await storage.get(["lucernOfflineQueue"]);
  return Array.isArray(data.lucernOfflineQueue) ? data.lucernOfflineQueue : [];
}

async function enqueueOfflineClip(payload, storage = chrome.storage.local) {
  const queue = await readOfflineQueue(storage);
  queue.push({
    ...payload,
    queuedAt: Date.now(),
  });
  const trimmed = queue.slice(-MAX_OFFLINE_QUEUE);
  await storage.set({ lucernOfflineQueue: trimmed });
  return trimmed.length;
}

async function postSingleClip(serverUrl, token, payload, fetchImpl = fetch) {
  const res = await fetchImpl(`${serverUrl.replace(/\/+$/, "")}/api/clipper/ingest`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      url: payload.url || "",
      title: payload.title || "",
      excerpt: payload.excerpt || "",
      tags: Array.isArray(payload.tags) ? payload.tags : [],
    }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    return { ok: false, httpStatus: res.status, error: data.detail || `HTTP ${res.status}` };
  }
  return { ok: true, data };
}

async function flushOfflineQueue(serverUrl, token, storage = chrome.storage.local, fetchImpl = fetch) {
  const queue = await readOfflineQueue(storage);
  if (!queue.length) return { flushed: 0, remaining: 0 };
  const remaining = [];
  let flushed = 0;
  for (let i = 0; i < queue.length; i += 1) {
    try {
      const result = await postSingleClip(serverUrl, token, queue[i], fetchImpl);
      if (result.ok) {
        flushed += 1;
      } else if (result.httpStatus === 401 || result.httpStatus === 403 || result.httpStatus === 429) {
        // Preserve offline queue on auth expiry/revocation or rate-limit so user clips are never lost.
        remaining.push(...queue.slice(i));
        break;
      } else if (result.httpStatus && result.httpStatus >= 400 && result.httpStatus < 500) {
        // Drop permanently malformed payload (e.g. 400/413/422 blocked scheme) so it doesn't stall valid items.
        continue;
      } else {
        remaining.push(...queue.slice(i));
        break;
      }
    } catch {
      remaining.push(...queue.slice(i));
      break;
    }
  }
  await storage.set({ lucernOfflineQueue: remaining });
  return { flushed, remaining: remaining.length };
}

async function sendClipToLucern(payload, storage = chrome.storage.local, fetchImpl = fetch) {
  const stored = await storage.get(["lucernServerUrl", "lucernClipToken"]);
  let serverUrl = (stored.lucernServerUrl || DEFAULT_SERVER).replace(/\/+$/, "");
  const token = String(stored.lucernClipToken || "").trim();

  if (!isLoopbackServerUrl(serverUrl)) {
    return { ok: false, error: "Server URL must point to localhost / 127.0.0.1 / [::1]." };
  }
  if (!token.startsWith("dt_clip_")) {
    return {
      ok: false,
      error: "Configure your scoped dt_clip_... token from Lucern Settings -> Data & Sync first.",
    };
  }

  try {
    const firstTry = await postSingleClip(serverUrl, token, payload, fetchImpl);
    if (firstTry.ok) {
      const flushRes = await flushOfflineQueue(serverUrl, token, storage, fetchImpl);
      return { ok: true, data: firstTry.data, serverUrl, flushed: flushRes.flushed, queuedCount: flushRes.remaining };
    }
    return firstTry;
  } catch {
    // Configured port may be stale (e.g. Electron Desktop picked 18801..18810) -> auto-discover!
    const discovered = await discoverLocalLucernServer(serverUrl, fetchImpl);
    if (discovered) {
      serverUrl = discovered;
      await storage.set({ lucernServerUrl: serverUrl });
      try {
        const retry = await postSingleClip(serverUrl, token, payload, fetchImpl);
        if (retry.ok) {
          const flushRes = await flushOfflineQueue(serverUrl, token, storage, fetchImpl);
          return {
            ok: true,
            data: retry.data,
            serverUrl,
            discovered: true,
            flushed: flushRes.flushed,
            queuedCount: flushRes.remaining,
          };
        }
        return retry;
      } catch {
        // fall through to offline queue
      }
    }
    const queuedCount = await enqueueOfflineClip(payload, storage);
    return {
      ok: false,
      queued: true,
      queuedCount,
      error: `Lucern offline — saved to local retry queue (${queuedCount} pending).`,
    };
  }
}

if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.onMessage) {
  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (!message) return false;
    if (message.type === "LUCERN_CLIP_INGEST") {
      void sendClipToLucern(message.payload).then(sendResponse);
      return true;
    }
    if (message.type === "LUCERN_CLIP_DISCOVER") {
      void (async () => {
        const stored = await chrome.storage.local.get(["lucernServerUrl"]);
        const discovered = await discoverLocalLucernServer(stored.lucernServerUrl || DEFAULT_SERVER);
        if (discovered) {
          await chrome.storage.local.set({ lucernServerUrl: discovered });
          sendResponse({ ok: true, serverUrl: discovered });
        } else {
          sendResponse({ ok: false, error: "No local Lucern instance found on ports 18801-18810 or 8001." });
        }
      })();
      return true;
    }
    if (message.type === "LUCERN_CLIP_QUEUE_STATUS") {
      void readOfflineQueue().then((q) => sendResponse({ ok: true, count: q.length }));
      return true;
    }
    if (message.type === "LUCERN_CLIP_FLUSH_QUEUE") {
      void (async () => {
        const stored = await chrome.storage.local.get(["lucernServerUrl", "lucernClipToken"]);
        const token = String(stored.lucernClipToken || "").trim();
        if (!token.startsWith("dt_clip_")) {
          sendResponse({ ok: false, error: "Configure your dt_clip_... token first." });
          return;
        }
        const target = (await discoverLocalLucernServer(stored.lucernServerUrl || DEFAULT_SERVER))
          || (stored.lucernServerUrl || DEFAULT_SERVER);
        await chrome.storage.local.set({ lucernServerUrl: target });
        const res = await flushOfflineQueue(target, token);
        sendResponse({ ok: true, serverUrl: target, ...res });
      })();
      return true;
    }
    return false;
  });
}

if (typeof globalThis !== "undefined") {
  globalThis.__LUCERN_CLIPPER_INTERNALS = {
    CANDIDATE_PORTS,
    isLoopbackServerUrl,
    discoverLocalLucernServer,
    sendClipToLucern,
    flushOfflineQueue,
  };
}
