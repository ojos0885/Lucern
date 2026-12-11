import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const clipperDir = path.resolve(import.meta.dirname, "..");

function loadBackgroundHarness() {
  const source = fs.readFileSync(path.join(clipperDir, "background.js"), "utf8");
  const storeData = {};
  const storage = {
    async get(keys) {
      const out = {};
      for (const k of keys) out[k] = storeData[k];
      return out;
    },
    async set(obj) {
      Object.assign(storeData, obj);
    },
  };
  const sandbox = {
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
          return { ok: true, detected_academic_id: "2401.12345" };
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
        return { ok: true };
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
