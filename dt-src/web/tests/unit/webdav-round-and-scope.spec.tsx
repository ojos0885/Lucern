import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  TopbarSyncStatusPill,
  WEBDAV_SYNC_UPDATED_EVENT,
} from "@/features/sync-status/components/TopbarSyncStatusPill";
import { pullWebDavSync, pushWebDavSync } from "@/features/sync-status/transport/webdav-sync-client";

const state = vi.hoisted(() => ({ owner: "alice", workspace: "", fetch: vi.fn() }));
vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({
    enabled: false, userId: state.owner, activeFamilyProfileId: state.owner,
    statusAvailable: true, loading: false,
  }),
}));
const chrome = vi.hoisted(() => ({
  path: "/chat",
  onboarding: false as boolean | null,
}));
vi.mock("@/context/AppShellContext", () => ({
  useOptionalAppShellPrefs: () => ({ fullscreenOnboarding: chrome.onboarding }),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => chrome.path,
  useSearchParams: () => new URLSearchParams({ dt_workspace: state.workspace }),
}));
vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => state.workspace,
  workspaceIdOf: (query: URLSearchParams) => query.get("dt_workspace"),
}));
vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => state.fetch(...args),
  apiUrl: (path: string) => path,
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string, params?: object) => key + (params ? JSON.stringify(params) : "") }),
}));

const pill = "topbar-sync-status-pill";
const updated = () => window.dispatchEvent(new Event(WEBDAV_SYNC_UPDATED_EVENT));
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const config = (extra = {}) => reply({
  enabled: true, generation: "gen", last_sync_at: null,
  scope: { owner_id: state.owner, workspace_id: state.workspace, auth_mode: "local" },
  ...extra,
});
const pulled = () => reply({
  ok: true, generation: "gen", round_id: "pull-id", inserted_cards: 1, updated_states: 0, pulled_at: 11,
});
const pushed = () => reply({
  ok: true, generation: "gen", round_complete: true,
  card_count: 1, event_count: 0, bytes_uploaded: 20, pushed_at: 12,
});
const pushes = () => state.fetch.mock.calls.filter(([url]) => url.endsWith("/push"));
function later() {
  let resolve!: (value: Response) => void;
  const promise = new Promise<Response>(yes => { resolve = yes; });
  return { promise, resolve };
}

const events = vi.fn();
beforeEach(() => {
  chrome.path = "/chat";
  chrome.onboarding = false;
  state.owner = "alice";
  state.workspace = "";
  state.fetch.mockReset();
  events.mockReset();
  window.sessionStorage.clear();
  window.addEventListener(WEBDAV_SYNC_UPDATED_EVENT, events);
});
afterEach(() => {
  cleanup();
  window.removeEventListener(WEBDAV_SYNC_UPDATED_EVENT, events);
});

describe("WebDAV scope, round receipt and visible outcome", () => {
  it.each(["owner", "workspace"] as const)("discards deferred A after B and clears previous %s", async field => {
    const a = later(), b = later();
    const stale = config({ last_sync_at: Date.now() / 1000 });
    state.fetch.mockResolvedValueOnce(config()).mockReturnValueOnce(a.promise).mockReturnValueOnce(b.promise);
    const view = render(<TopbarSyncStatusPill />);
    await screen.findByTestId(pill);
    act(() => { updated(); });
    state[field] = "bob";
    view.rerender(<TopbarSyncStatusPill />);
    expect(screen.queryByTestId(pill)).toBeNull();
    await act(async () => b.resolve(config({ last_round_status: "failed" })));
    expect(await screen.findByTestId(pill)).toHaveTextContent("syncStatus.syncFailed");
    await act(async () => a.resolve(stale));
    expect(screen.getByTestId(pill)).toHaveTextContent("syncStatus.syncFailed");
  });

  it("never lets an older same-scope response supersede a manual round", async () => {
    const slow = later();
    state.fetch.mockResolvedValueOnce(config()).mockReturnValueOnce(slow.promise)
      .mockResolvedValueOnce(pulled()).mockResolvedValueOnce(pushed())
      .mockResolvedValueOnce(config({ last_round_status: "complete", last_sync_at: Date.now() / 1000 }));
    render(<TopbarSyncStatusPill />);
    const button = await screen.findByTestId(pill);
    act(() => { updated(); });
    fireEvent.click(button);
    await waitFor(() => expect(button).toHaveTextContent("syncStatus.justNow"));
    await act(async () => slow.resolve(config({ enabled: false })));
    expect(screen.getByTestId(pill)).toHaveTextContent("syncStatus.justNow");
    expect(pushes()).toHaveLength(1);
    expect(pushes()[0][1].headers.get("X-Lucern-WebDAV-Round")).toBe("pull-id");
  });

  it.each(["owner", "workspace"] as const)("cancels pull → push on %s change", async field => {
    const slow = later();
    state.fetch.mockResolvedValueOnce(config()).mockReturnValueOnce(slow.promise);
    const view = render(<TopbarSyncStatusPill />);
    fireEvent.click(await screen.findByTestId(pill));
    state[field] = "other";
    state.fetch.mockResolvedValueOnce(config());
    view.rerender(<TopbarSyncStatusPill />);
    expect(state.fetch.mock.calls[1][1].signal.aborted).toBe(true);
    await act(async () => slow.resolve(pulled()));
    expect(pushes()).toHaveLength(0);
    expect(events).not.toHaveBeenCalled();
  });

  it.each(["workspace not found", "local file missing", "No remote Lucern snapshot exists yet",
    { code: "webdav_snapshot_missing", generation: "other", round_id: "bad" }])(
    "no create on unrelated or stale 404 %j", async detail => {
      state.fetch.mockResolvedValueOnce(config()).mockResolvedValueOnce(reply({ detail }, 404))
        .mockResolvedValueOnce(config());
      render(<TopbarSyncStatusPill />);
      fireEvent.click(await screen.findByTestId(pill));
      await waitFor(() => expect(screen.getByTestId(pill)).toHaveTextContent("syncStatus.syncFailed"));
      expect(pushes()).toHaveLength(0);
      expect(events).not.toHaveBeenCalled();
    },
  );

  it("forwards only the matching conditional-create receipt", async () => {
    const detail = { code: "webdav_snapshot_missing", generation: "gen", round_id: "create-id" };
    state.fetch.mockResolvedValueOnce(config()).mockResolvedValueOnce(reply({ detail }, 404))
      .mockResolvedValueOnce(pushed()).mockResolvedValueOnce(config({ last_sync_at: Date.now() / 1000 }));
    render(<TopbarSyncStatusPill />);
    fireEvent.click(await screen.findByTestId(pill));
    await waitFor(() => expect(events).toHaveBeenCalledTimes(1));
    const headers = pushes()[0][1].headers;
    expect(headers.get("X-Lucern-WebDAV-Round")).toBe("create-id");
    expect(headers.get("X-Lucern-WebDAV-Generation")).toBe("gen");
  });

  it("preserves a lost 502 after pull across refresh and remount", async () => {
    state.fetch.mockImplementation(async (url: string) => {
      if (url.endsWith("/pull")) return pulled();
      if (url.endsWith("/push")) return reply({ detail: "gateway" }, 502);
      return config({ last_pull_at: Date.now() / 1000, last_status: "pull_ok", last_round_status: "incomplete" });
    });
    const view = render(<TopbarSyncStatusPill />);
    const button = await screen.findByTestId(pill);
    expect(button).toHaveTextContent("syncStatus.incomplete");
    expect(button).not.toHaveAttribute("title");
    expect(button).toHaveAccessibleName(/pull/);
    fireEvent.focus(button);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("pull");
    fireEvent.blur(button);
    fireEvent.click(button);
    await waitFor(() => expect(button).toHaveTextContent("syncStatus.syncFailed"));
    expect(events).not.toHaveBeenCalled();
    await act(async () => { updated(); });
    view.unmount();
    render(<TopbarSyncStatusPill />);
    expect(await screen.findByTestId(pill)).toHaveTextContent("syncStatus.syncFailed");
  });

  it.each(["empty", "false", "incomplete", "array"])("rejects 2xx %s on either step", async kind => {
    const bad = () => kind === "empty" ? new Response(null, { status: 200 })
      : reply(kind === "array" ? [] : { ok: kind !== "false" });
    state.fetch.mockImplementation(async () => bad());
    await expect(pullWebDavSync()).rejects.toThrow();
    await expect(pushWebDavSync()).rejects.toThrow();
    state.fetch.mockReset().mockResolvedValueOnce(config()).mockResolvedValueOnce(pulled())
      .mockResolvedValueOnce(bad()).mockResolvedValueOnce(config());
    render(<TopbarSyncStatusPill />);
    fireEvent.click(await screen.findByTestId(pill));
    await waitFor(() => expect(screen.getByTestId(pill)).toHaveTextContent("syncStatus.syncFailed"));
    expect(events).not.toHaveBeenCalled();
  });
});

it("only loads the chat sync badge after onboarding has ruled out full-screen setup", async () => {
  chrome.onboarding = null;
  state.fetch.mockResolvedValueOnce(config());
  const view = render(<TopbarSyncStatusPill />);
  expect(state.fetch).not.toHaveBeenCalled();
  chrome.onboarding = true;
  view.rerender(<TopbarSyncStatusPill />);
  expect(state.fetch).not.toHaveBeenCalled();
  chrome.onboarding = false;
  view.rerender(<TopbarSyncStatusPill />);
  expect(await screen.findByTestId(pill)).toBeInTheDocument();
  expect(state.fetch).toHaveBeenCalledTimes(1);
});

it("keeps sync status available outside chat when onboarding has not run", async () => {
  chrome.path = "/reading";
  chrome.onboarding = null;
  state.fetch.mockResolvedValueOnce(config());
  render(<TopbarSyncStatusPill />);
  expect(await screen.findByTestId(pill)).toBeInTheDocument();
});
