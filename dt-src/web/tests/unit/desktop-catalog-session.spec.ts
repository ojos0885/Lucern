import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { clearClientCache } from "@/lib/client-cache";
import { invalidateLLMOptionsCache, listLLMOptions, readCachedLLMOptions } from "@/lib/llm-options";
import { readPrincipalLocal } from "@/lib/principal-storage";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";

function asUser(user_id: string) {
  updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id });
}

function catalog(id: string) {
  return Response.json({
    active: { profile_id: id, model_id: id },
    options: [{ profile_id: id, model_id: id, profile_name: id, model: id }],
  });
}

function delayFirst() {
  let finish!: (value: Response) => void;
  const first = new Promise<Response>((resolve) => { finish = resolve; });
  const fetch = vi.spyOn(globalThis, "fetch")
    .mockReturnValueOnce(first)
    .mockImplementation(async () => catalog("fresh"));
  return { finish, fetch };
}

beforeEach(() => {
  clearClientCache();
  window.history.replaceState({}, "", "/chat?dt_workspace=algebra");
  asUser("alice");
});

afterEach(() => {
  vi.restoreAllMocks();
  clearClientCache();
  updateRecoveryPrincipal(null);
  window.localStorage.clear();
  window.sessionStorage.clear();
  window.history.replaceState({}, "", "/");
});

it.each(["owner", "workspace", "forced refresh", "invalidation"])(
  "discards the older response after %s, including persisted data",
  async (scenario) => {
    const { finish, fetch } = delayFirst();
    const late = listLLMOptions();
    if (scenario === "owner") asUser("bob");
    if (scenario === "workspace") window.history.replaceState({}, "", "/chat?dt_workspace=literature");
    if (scenario === "invalidation") invalidateLLMOptionsCache();
    await listLLMOptions({ force: scenario === "forced refresh" });
    finish(catalog("obsolete"));
    await expect(late).rejects.toMatchObject({ name: "AbortError" });
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(readCachedLLMOptions()?.active?.profile_id).toBe("fresh");
    clearClientCache();
    expect(readPrincipalLocal("lucern.llm_options.v1")).not.toContain("obsolete");
    expect(readCachedLLMOptions()?.active?.profile_id).toBe("fresh");
  },
);

it("joins concurrent consumers and never reuses data across workspaces", async () => {
  const { finish, fetch } = delayFirst();
  const waiting = [listLLMOptions(), listLLMOptions()];
  finish(catalog("original"));
  const [first, second] = await Promise.all(waiting);
  expect(first).toBe(second);
  expect(fetch).toHaveBeenCalledTimes(1);
  window.history.replaceState({}, "", "/chat?dt_workspace=literature");
  expect(readCachedLLMOptions()).toBeUndefined();
  window.history.replaceState({}, "", "/chat?dt_workspace=algebra");
  expect(readCachedLLMOptions()?.active?.profile_id).toBe("original");
});
