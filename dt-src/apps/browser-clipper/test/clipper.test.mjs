import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const clipperDir = path.resolve(import.meta.dirname, "..");

function loadBackgroundHarness(storeData = {}) {
  const source = fs.readFileSync(path.join(clipperDir, "background.js"), "utf8");
  const storage = {
    async get(keys) {
      const out = {};
      for (const k of keys) out[k] = structuredClone(storeData[k]);
      return out;
    },
    async set(obj) {
      Object.assign(storeData, structuredClone(obj));
    },
  };
  const sandbox = {
    crypto: globalThis.crypto,
    URL,
    AbortController,
    setTimeout,
    clearTimeout,
    Date,
    chrome: {
      storage: { local: storage },
      runtime: { onMessage: { addListener() {} } },
    },
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(source, sandbox);
  return { internals: sandbox.__LUCERN_CLIPPER_INTERNALS, storage, storeData };
}

test("manifest.json aligns host_permissions with loopback IPv6 and scripting permission", () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(clipperDir, "manifest.json"), "utf8"));
  assert.ok(manifest.permissions.includes("activeTab"));
  assert.ok(manifest.permissions.includes("scripting"));
  assert.ok(manifest.host_permissions.includes("http://127.0.0.1/*"));
  assert.ok(manifest.host_permissions.includes("http://localhost/*"));
  assert.ok(manifest.host_permissions.includes("http://[::1]/*"));
});

test("clipper auto-discovers Electron Desktop port 18803 when default 8001 is down", async () => {
  const { internals, storage, storeData } = loadBackgroundHarness();
  await storage.set({
    lucernServerUrl: "http://127.0.0.1:8001",
    lucernClipToken: "dt_clip_test_token_123456",
  });

  const mockFetch = async (url, init) => {
    if (url === "http://127.0.0.1:18803/health/live") {
      return { ok: true, status: 200 };
    }
    if (url === "http://127.0.0.1:18803/api/clipper/ingest" && init.method === "POST") {
      return {
        ok: true,
        status: 200,
        async json() {
          return { ok: true, capture_id: "cap-1", detected_academic_id: "2401.12345" };
        },
      };
    }
    throw new Error("ECONNREFUSED");
  };

  const res = await internals.sendClipToLucern(
    { url: "https://arxiv.org/abs/2401.12345", title: "Test Paper", excerpt: "Abstract", tags: ["browser-clip"] },
    storage,
    mockFetch,
  );
  assert.equal(res.ok, true);
  assert.equal(res.discovered, true);
  assert.equal(res.serverUrl, "http://127.0.0.1:18803");
  assert.equal(storeData.lucernServerUrl, "http://127.0.0.1:18803");
});

test("clipper queues clip offline when unreachable and flushes when server returns", async () => {
  const { internals, storage, storeData } = loadBackgroundHarness();
  await storage.set({
    lucernServerUrl: "http://127.0.0.1:18801",
    lucernClipToken: "dt_clip_test_token_123456",
  });

  const offlineFetch = async () => {
    throw new Error("ECONNREFUSED");
  };

  const queuedRes = await internals.sendClipToLucern(
    { url: "https://example.org/paper", title: "Offline Paper", excerpt: "Notes", tags: ["browser-clip"] },
    storage,
    offlineFetch,
  );
  assert.equal(queuedRes.ok, false);
  assert.equal(queuedRes.queued, true);
  assert.equal(queuedRes.queuedCount, 1);
  assert.equal(storeData.lucernOfflineQueue.length, 1);

  const postedUrls = [];
  const onlineFetch = async (url, init) => {
    postedUrls.push(JSON.parse(init.body).url);
    return {
      ok: true,
      status: 200,
      async json() {
        return { ok: true, capture_id: "cap-2" };
      },
    };
  };

  const secondRes = await internals.sendClipToLucern(
    { url: "https://example.org/paper-2", title: "Online Paper", excerpt: "Notes 2", tags: ["browser-clip"] },
    storage,
    onlineFetch,
  );
  assert.equal(secondRes.ok, true);
  assert.equal(secondRes.flushed, 1);
  assert.equal(secondRes.queuedCount, 0);
  assert.deepEqual(postedUrls, ["https://example.org/paper-2", "https://example.org/paper"]);
});

const server = "http://127.0.0.1:18801";
const token = "dt_clip_fake_test_secret_only";
const config = () => ({ lucernClipToken: token, lucernServerUrl: server });
const clip = title => ({ title, url: "https://example.org/same", excerpt: title, tags: [] });
const receipt = () => Response.json({ ok: true, capture_id: "cap-confirmed" });

test("legacy migration and two enqueues survive overlapping flushes and a worker restart", async () => {
  const state = { ...config(), lucernOfflineQueue: [clip("old")] };
  const { internals, storage } = loadBackgroundHarness(state);
  const entered = Promise.withResolvers();
  const resume = Promise.withResolvers();
  let requests = 0;
  const blocked = async (_, options) => {
    requests++;
    const id = JSON.parse(options.body).operation_id;
    assert.ok(id && id === state.lucernOfflineQueue[0].operation_id);
    entered.resolve();
    await resume.promise;
    return receipt();
  };
  const first = internals.flushOfflineQueue(server, token, storage, blocked);
  await entered.promise;
  const second = internals.flushOfflineQueue(server, token, storage, blocked);
  assert.equal(first, second);
  await Promise.all(["A", "B"].map(name => internals.sendClipToLucern(clip(name), storage, blocked)));
  assert.equal(state.lucernOfflineQueue.length, 3);
  const ids = state.lucernOfflineQueue.map(item => item.operation_id);
  assert.equal(new Set(ids).size, 3);
  resume.resolve();
  assert.equal((await first).remaining, 2);
  assert.equal(requests, 1);
  assert.deepEqual(state.lucernOfflineQueue.map(item => item.operation_id), ids.slice(1));
  const restarted = loadBackgroundHarness(state);
  const sent = [];
  await restarted.internals.flushOfflineQueue(server, token, restarted.storage, async (_, options) => {
    sent.push(JSON.parse(options.body).operation_id);
    return receipt();
  });
  assert.deepEqual(sent, ids.slice(1));
  assert.equal(state.lucernOfflineQueue.length, 0);
});

test("first POST and recovery after a lost acknowledgement always use the pre-persisted operation", async () => {
  const { internals, storage, storeData } = loadBackgroundHarness(config());
  const ids = [];
  const result = await internals.sendClipToLucern(clip("first"), storage, async (_, options) => {
    if (options.method === "GET") return { ok: true };
    const id = JSON.parse(options.body).operation_id;
    assert.equal(id, storeData.lucernOfflineQueue[0].operation_id);
    ids.push(id);
    if (ids.length === 1) throw new Error("response lost");
    return receipt();
  });
  assert.equal(result.ok, true);
  assert.ok(ids[0] && ids[0] === ids[1]);
  assert.equal(storeData.lucernOfflineQueue.length, 0);
});

test("2xx HTML, empty, partial and negative receipts never acknowledge a clip", async () => {
  const { internals, storage, storeData } = loadBackgroundHarness(config());
  const replies = [new Response("not JSON"), new Response(null, { status: 204 }),
    Response.json({ ok: true }), Response.json({ ok: true, capture_id: " " }),
    Response.json({ ok: 1, capture_id: "cap" }), Response.json({ ok: false, capture_id: "cap" })];
  for (const reply of replies) {
    const result = await internals.sendClipToLucern(clip("independent click"), storage, async () => reply);
    assert.equal(result.ok, false);
    assert.equal(result.queued, true);
  }
  assert.equal(new Set(storeData.lucernOfflineQueue.map(row => row.operation_id)).size, replies.length);
});

test("timeout settles even when the transport or body parser ignores abort", async () => {
  const { internals } = loadBackgroundHarness();
  for (const waitingForBody of [false, true]) {
    let signal;
    const result = await internals.postSingleClip(server, token, clip("slow"), (_, init) => {
      signal = init.signal;
      const hang = new Promise(() => {});
      return waitingForBody ? { ok: true, json: () => hang } : hang;
    }, 10);
    assert.equal(result.ok, false);
    assert.equal(signal.aborted, true);
    assert.match(result.error, /timed out/);
  }
});

test("99 + 1 fits, 101 is refused without mutating old clips, failures also count", async () => {
  const { storage, storeData, internals } = loadBackgroundHarness({
    ...config(), lucernOfflineQueue: Array.from({ length: 99 }, (_, i) => clip(String(i))),
  });
  assert.equal((await internals.queueStatus(storage)).count, 99);
  await internals.enqueueOfflineClip(clip("100"), storage);
  const before = structuredClone(storeData.lucernOfflineQueue);
  const draft = clip("101");
  const result = await internals.sendClipToLucern(draft, storage, () => assert.fail("unexpected POST"));
  assert.equal(result.full, true);
  assert.equal(result.ok, false);
  assert.equal(result.count, 100);
  assert.deepEqual(before, storeData.lucernOfflineQueue);
  assert.deepEqual(storeData.lucernClipDraft, draft);
  assert.equal(draft.title, "101");
  let n = 0;
  const failed = await internals.flushOfflineQueue(server, token, storage, async () =>
    new Response(null, { status: ++n === 1 ? 413 : 429 }));
  assert.equal(failed.remaining, 99);
  assert.equal(failed.failedCount, 1);
  assert.equal((await internals.enqueueOfflineClip(draft, storage)).full, true);
});

test("413 and 422 go to editable failures while valid neighbours are acknowledged and 429 retries", async () => {
  const { storage, storeData, internals } = loadBackgroundHarness({
    ...config(), lucernOfflineQueue: ["good", "large", "bad", "valid", "retry"].map(clip),
  });
  const results = [200, 413, 422, 200, 429];
  const result = await internals.flushOfflineQueue(server, token, storage, async () => {
    const status = results.shift();
    return status === 200 ? receipt() : new Response(null, { status });
  });
  assert.equal(result.ok, false);
  assert.deepEqual([result.flushed, result.failedCount, result.remaining], [2, 2, 1]);
  assert.deepEqual(storeData.lucernFailedClips.map(item => item.httpStatus), [413, 422]);
  const [large, bad] = storeData.lucernFailedClips;
  await internals.deleteFailedClip(large.operation_id, storage);
  const resent = await internals.sendClipToLucern(clip("fixed"), storage, receipt, bad.operation_id);
  assert.equal(resent.ok, true);
  assert.equal(resent.flushed, 1);
  assert.equal((await internals.queueStatus(storage)).count, 0);
});
