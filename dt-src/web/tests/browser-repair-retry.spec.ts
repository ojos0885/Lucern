import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { runBrowserRepair, type BrowserRepairResponse } from "@/lib/learning-browser";

const mocks = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/lib/api", () => ({ apiFetch: mocks.fetch, apiUrl: (value: string) => value }));

const repair: BrowserRepairResponse = {
  repaired: true, actions_taken: [], diagnostics: {
    overall: "healthy", strategy: "direct", active_route: "direct", local_proxy_ports: [],
    system_proxy_configured: false, gateway_mode: "direct", checks: [],
  },
};

beforeEach(() => {
  mocks.fetch.mockResolvedValue({ ok: true, json: async () => repair });
});
afterEach(() => { delete window.learningBrowser; });

it.each(["explicit-error", "lost-result"])("does not repeat a mutating repair after %s", async (kind) => {
  const command = kind === "explicit-error"
    ? vi.fn().mockResolvedValue({ ok: false, error: "browser_connection_failed" })
    : vi.fn().mockRejectedValue(new Error("result lost after dispatch"));
  window.learningBrowser = { command, onState: () => () => {} };
  await expect(runBrowserRepair({ strategy: "direct" })).rejects.toThrow();
  expect(command).toHaveBeenCalledTimes(1);
  expect(mocks.fetch).not.toHaveBeenCalled();
});

it("uses HTTP once when there is no native bridge", async () => {
  await expect(runBrowserRepair({ strategy: "direct" })).resolves.toEqual({ repair });
  expect(mocks.fetch).toHaveBeenCalledTimes(1);
});

it("keeps compatibility with an older bridge that returns an unhandled success", async () => {
  const command = vi.fn().mockResolvedValue({ ok: true });
  window.learningBrowser = { command, onState: () => () => {} };
  await expect(runBrowserRepair()).resolves.toEqual({ repair });
  expect(mocks.fetch).toHaveBeenCalledTimes(1);
  expect(command).toHaveBeenCalledTimes(2);
});
