import assert from "node:assert/strict";
import test from "node:test";
import {
  clearSwrCache,
  getSwrSnapshot,
  invalidateSwr,
  mutateSwrOptimistic,
  swrQuery,
} from "@/shared/api/swr-cache";

test("swrQuery deduplicates concurrent in-flight requests and serves fresh cache", async () => {
  clearSwrCache();
  let calls = 0;
  const fetcher = async () => {
    calls += 1;
    await new Promise((r) => setTimeout(r, 15));
    return { xp: 420 };
  };

  const [a, b] = await Promise.all([
    swrQuery("k:growth", fetcher, { staleTimeMs: 5000 }),
    swrQuery("k:growth", fetcher, { staleTimeMs: 5000 }),
  ]);
  assert.equal(calls, 1);
  assert.deepEqual(a, { xp: 420 });
  assert.deepEqual(b, { xp: 420 });

  const c = await swrQuery("k:growth", fetcher, { staleTimeMs: 5000 });
  assert.equal(calls, 1);
  assert.deepEqual(c, { xp: 420 });

  invalidateSwr("k:", { prefix: true });
  await swrQuery("k:growth", fetcher, { staleTimeMs: 5000 });
  assert.equal(calls, 2);
});

test("mutateSwrOptimistic updates immediately and rolls back cleanly on server error", async () => {
  clearSwrCache();
  await swrQuery("k:item", async () => ({ liked: false }), { staleTimeMs: 5000 });

  const failPromise = mutateSwrOptimistic(
    "k:item",
    () => ({ liked: true }),
    async () => {
      assert.deepEqual(getSwrSnapshot<{ liked: boolean }>("k:item").data, { liked: true });
      throw new Error("network_down");
    },
  );
  await assert.rejects(failPromise, /network_down/);
  assert.deepEqual(getSwrSnapshot<{ liked: boolean }>("k:item").data, { liked: false });
});
