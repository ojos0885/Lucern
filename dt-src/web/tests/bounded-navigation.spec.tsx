import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { useSidebarSessions } from "@/components/sidebar/useSidebarSessions";
import { useLearningIndex } from "@/hooks/useLearningIndex";
import { apiFetch } from "@/lib/api";
import { clearClientCache } from "@/lib/client-cache";
import { learningLibrary, invalidateLearningLibraryCache } from "@/lib/learning-library";
import { listAllSessions, listTaskSessions } from "@/lib/session-api";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("next/navigation", () => ({ usePathname: () => "/learning" }));
vi.mock("@/lib/api", () => ({ apiUrl: (path: string) => path, apiFetch: vi.fn() }));
vi.mock("@/lib/learning-api", () => ({ fetchMasteryTopicIndex: () => new Promise(() => {}) }));
vi.mock("@/lib/reading-workspace-api", () => ({ fetchReadingCollectionIndex: async () => [] }));

const fetcher = vi.mocked(apiFetch);
const reply = (value: unknown) => new Response(JSON.stringify(value));
const row = (ws: string, id = "shared") => ({ session_id: id, content_workspace_id: ws });

function query(n: number) {
  return new URL(String(fetcher.mock.calls[n][0]), "http://localhost").searchParams;
}

beforeEach(() => {
  fetcher.mockReset();
  clearClientCache();
  window.history.replaceState(null, "", "/chat?dt_workspace=elsewhere");
});

it("polls exact workspace/id pairs once and never follows an unrelated history cursor", async () => {
  fetcher.mockImplementation(async () => reply({ sessions: [row("a")], next_cursor: "unused" }));
  await listTaskSessions([{ workspaceId: "a", id: "shared" }]);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(query(0).get("all_workspaces")).toBe("true");
  expect(query(0).getAll("target")).toEqual([JSON.stringify(["a", "shared"])]);
  expect(query(0).has("offset")).toBe(false);
  const batch = Array.from({ length: 51 }, (_, id) => ({ workspaceId: "b", id: String(id) }));
  await listTaskSessions([...batch, batch[0]]);
  expect(fetcher).toHaveBeenCalledTimes(3);
  expect(query(1).getAll("target")).toHaveLength(50);
  expect(query(2).getAll("target")).toEqual([JSON.stringify(["b", "50"])]);
});

it("isolates a retired origin and ignores a same-id status from a different workspace", async () => {
  fetcher.mockResolvedValueOnce(new Response(null, { status: 422 }))
    .mockResolvedValueOnce(reply({ sessions: [row("retired"), row("valid")] }));
  const result = await listTaskSessions([
    { workspaceId: "retired", id: "shared" }, { workspaceId: "valid", id: "shared" },
  ]);
  expect(result).toEqual([row("valid")]);
  expect(query(0).getAll("target")).toEqual([JSON.stringify(["retired", "shared"])]);
  expect(query(1).getAll("target")).toEqual([JSON.stringify(["valid", "shared"])]);
});

it("bounds discovery of unbound drafts to one recent page per origin", async () => {
  fetcher.mockImplementation(async () => reply({ sessions: Array(50).fill(row("a")) }));
  await listTaskSessions([{ workspaceId: "a", id: "draft_1" }, { workspaceId: "a", id: "draft_2" }]);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(query(0).get("dt_workspace")).toBe("a");
  expect(query(0).get("limit")).toBe("50");
  expect(query(0).has("all_workspaces")).toBe(false);
});

it("renders the first page before labels and fetches more only on demand", async () => {
  fetcher.mockResolvedValueOnce(reply({ sessions: [row("a")], next_cursor: "next" }))
    .mockResolvedValueOnce(reply({ sessions: [row("b"), row("a")], next_cursor: null }));
  const { result } = renderHook(() => useSidebarSessions());
  await act(() => result.current.refreshSessions());
  await waitFor(() => expect(result.current.sessions).toEqual([row("a")]));
  expect(fetcher).toHaveBeenCalledTimes(1);
  await act(async () => {
    const more = result.current.onLoadMoreSessions!;
    await Promise.all([more(), more()]);
  });
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(query(1).get("cursor")).toBe("next");
  expect(result.current.sessions).toEqual([row("a"), row("b")]);
  expect(result.current.onLoadMoreSessions).toBeUndefined();
  expect(result.current.sessionForAction("shared")).toBeUndefined();
});

it("discards an old continuation when a mutation refresh wins", async () => {
  let resolve!: (r: Response) => void;
  fetcher.mockResolvedValueOnce(reply({ sessions: [row("a")], next_cursor: "old" }))
    .mockReturnValueOnce(new Promise<Response>(finish => { resolve = finish; }))
    .mockResolvedValueOnce(reply({ sessions: [row("new")], next_cursor: null }));
  const { result } = renderHook(() => useSidebarSessions());
  await act(() => result.current.refreshSessions());
  await act(async () => {
    const late = result.current.onLoadMoreSessions!();
    await result.current.refreshSessions(true);
    resolve(reply({ sessions: [row("late")] }));
    await late;
  });
  expect(result.current.sessions).toEqual([row("new")]);
});

it("uses cursors for explicit complete-account actions even after a short page", async () => {
  fetcher.mockResolvedValueOnce(reply({ sessions: [row("a")], next_cursor: "[1,\"a\",\"shared\"]" }))
    .mockResolvedValueOnce(reply({ sessions: [row("a"), row("b")], has_more: false }));
  expect(await listAllSessions({ allWorkspaces: true })).toEqual([row("a"), row("b")]);
  expect(query(1).has("offset")).toBe(false);
  expect(query(1).has("cursor")).toBe(true);
});

it("separates pages, searches and workspace-scoped invalidation from the legacy cache", async () => {
  fetcher.mockImplementation(async () => reply({ items: [], total: 0 }));
  const opts = { limit: 1, offset: 1, search: "x & y" };
  await learningLibrary("materials");
  await learningLibrary("materials", opts);
  await learningLibrary("materials", opts);
  await learningLibrary("materials", { ...opts, offset: 2 });
  expect(fetcher).toHaveBeenCalledTimes(3);
  expect(query(0).has("limit")).toBe(false);
  expect(query(1).get("search")).toBe(opts.search);
  expect(query(2).get("offset")).toBe("2");
  window.history.replaceState(null, "", "/chat?dt_workspace=other");
  await learningLibrary("materials", opts);
  invalidateLearningLibraryCache("materials");
  await learningLibrary("materials", opts);
  window.history.replaceState(null, "", "/chat?dt_workspace=elsewhere");
  await learningLibrary("materials", opts);
  expect(fetcher).toHaveBeenCalledTimes(5);
});

it("ignores a late learning index from another workspace without starting a history timer", async () => {
  const payload = (ws: string) => reply({ sources: { watching: [row(ws)] }, failed: [] });
  let finish!: (r: Response) => void;
  fetcher.mockReturnValueOnce(new Promise<Response>(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(payload("new"));
  const timer = vi.spyOn(window, "setInterval");
  const { result, rerender, unmount } = renderHook(() => useLearningIndex());
  try {
    expect(fetcher).toHaveBeenCalledTimes(1);
    window.history.replaceState(null, "", "/learning?dt_workspace=new");
    rerender();
    await waitFor(() => expect(result.current.sources.watching).toEqual([row("new")]));
    await act(async () => { finish(payload("old")); });
    expect(result.current.sources.watching).toEqual([row("new")]);
    expect(timer.mock.calls.some(([, delay]) => delay === 30000)).toBe(false);
  } finally {
    timer.mockRestore();
    unmount();
  }
});
