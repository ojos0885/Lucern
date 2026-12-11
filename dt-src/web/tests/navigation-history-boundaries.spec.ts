import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  buildNavEntry,
  goBackInApp,
  goForwardInApp,
  getNavigationHistorySnapshot,
  recordNavigation,
  resetNavigationHistoryForTest,
  resolveFallbackBackHref,
} from "@/lib/navigation-history";
import { rememberWorkspaceId, selectWorkspace } from "@/lib/workspace-scope";

vi.mock("@/lib/workspace-scope", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/workspace-scope")>(),
  selectWorkspace: vi.fn().mockResolvedValue(undefined),
}));

beforeEach(() => {
  resetNavigationHistoryForTest();
  sessionStorage.clear();
  rememberWorkspaceId("");
  vi.mocked(selectWorkspace).mockReset();
  vi.mocked(selectWorkspace).mockResolvedValue(undefined);
});

describe("navigation history workspace and URL boundaries", () => {
  it("keeps separate entries when the same page belongs to different workspaces and commits on settle", () => {
    recordNavigation("/learning", "dt_workspace=ws-a");
    recordNavigation("/learning", "dt_workspace=ws-b");
    expect(getNavigationHistorySnapshot().entries).toHaveLength(2);
    expect(getNavigationHistorySnapshot().index).toBe(1);

    // Cross-workspace back does NOT mutate index prematurely before selectWorkspace settles
    expect(goBackInApp(vi.fn())).toBe(true);
    expect(selectWorkspace).toHaveBeenCalledWith("ws-a", "http://localhost/learning?dt_workspace=ws-a");
    expect(getNavigationHistorySnapshot().index).toBe(1);
    expect(getNavigationHistorySnapshot().isTransitioning).toBe(true);

    // When selectWorkspace finishes and Next renders ws-a, index settles at 0 and Forward becomes available
    recordNavigation("/learning", "dt_workspace=ws-a");
    expect(getNavigationHistorySnapshot().index).toBe(0);
    expect(getNavigationHistorySnapshot().isTransitioning).toBe(false);

    // Cross-workspace forward targets ws-b
    expect(goForwardInApp(vi.fn())).toBe(true);
    expect(selectWorkspace).toHaveBeenLastCalledWith("ws-b", "http://localhost/learning?dt_workspace=ws-b");
  });

  it("reverts pending cross-workspace navigation on workspace-switch-error without corrupting index", () => {
    recordNavigation("/learning", "dt_workspace=ws-a");
    recordNavigation("/learning", "dt_workspace=ws-b");
    expect(getNavigationHistorySnapshot().index).toBe(1);

    expect(goBackInApp(vi.fn())).toBe(true);
    expect(getNavigationHistorySnapshot().isTransitioning).toBe(true);

    window.dispatchEvent(new CustomEvent("deeptutor:workspace-switch-error"));
    expect(getNavigationHistorySnapshot().index).toBe(1);
    expect(getNavigationHistorySnapshot().isTransitioning).toBe(false);
  });

  it("captures the original general workspace before the user switches workspaces", () => {
    recordNavigation("/learning/books/book-a", "page=25");
    rememberWorkspaceId("ws-b");
    recordNavigation("/learning", "dt_workspace=ws-b");
    const push = vi.fn();
    goBackInApp(push);
    expect(push).not.toHaveBeenCalled();
    expect(selectWorkspace).toHaveBeenCalledWith("", "http://localhost/learning/books/book-a?page=25&dt_workspace=");
  });

  it("normalizes trailing slashes and rejects unsafe or external URLs", () => {
    expect(buildNavEntry("/notebooks/nb-1/", "")?.pathname).toBe("/notebooks/nb-1");
    expect(buildNavEntry("//evil.example/path", "")).toBeNull();
    expect(buildNavEntry("/\\evil.example/path", "")).toBeNull();
    expect(buildNavEntry("/login", "")).toBeNull();
    expect(buildNavEntry("/settings", "")).toBeNull();
  });

  it.each(["//outside.example/path", "/\\outside.example/path"])("rejects a cached external target %s", (href) => {
    sessionStorage.setItem("deeptutor:nav-history:v1", JSON.stringify({
      entries: [
        { href, pathname: href, key: href },
        { href: "/learning", pathname: "/learning", key: "/learning" },
      ],
      index: 1,
    }));
    expect(getNavigationHistorySnapshot().entries).toHaveLength(1);
    const push = vi.fn();
    expect(goBackInApp(push, { pathname: "/learning" })).toBe(false);
    expect(push).not.toHaveBeenCalled();
    sessionStorage.setItem("deeptutor:settings-return", href);
    expect(resolveFallbackBackHref("/settings/models")).toBe("/chat");
  });
});
