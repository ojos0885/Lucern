import { beforeEach, expect, it, vi } from "vitest";
import { batchDeleteSessionsAcrossWorkspaces, type SessionSummary } from "@/lib/session-api";

const fixture = vi.hoisted(() => ({
  fetch: vi.fn(), clear: vi.fn(), invalidate: vi.fn(), changed: vi.fn(),
}));
vi.mock("@/lib/api", () => ({ apiFetch: fixture.fetch, apiUrl: (url: string) => url }));
vi.mock("@/lib/failed-submissions", () => ({ clearFailedSubmission: fixture.clear }));
vi.mock("@/lib/client-cache", () => ({ invalidateClientCache: fixture.invalidate, withClientCache: vi.fn() }));
vi.mock("@/lib/session-events", () => ({ notifySessionsChanged: fixture.changed }));

function row(id: string, workspaceId?: string, preference?: string): SessionSummary {
  return {
    id, session_id: id, title: id, created_at: 1, updated_at: 1,
    message_count: 1, last_message: "", content_workspace_id: workspaceId,
    preferences: { workspace_id: preference },
  };
}

function reply(deleted: number, missing = 0, failedIds: string[] = []) {
  return new Response(JSON.stringify({ deleted, missing, failed: failedIds.length, failed_ids: failedIds }));
}

function requests() {
  return fixture.fetch.mock.calls.map(([input, init]) => {
    const url = new URL(input, "http://localhost");
    return {
      path: url.pathname, workspace: url.searchParams.get("dt_workspace"),
      hasScope: url.searchParams.has("dt_workspace"), method: init.method,
      ids: (JSON.parse(init.body) as { session_ids: string[] }).session_ids,
    };
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  fixture.fetch.mockReset();
  window.history.replaceState({}, "", "/chat?dt_workspace=unrelated-active-workspace");
});

it("uses each row's authoritative storage scope, including explicit general scope, and deduplicates selections", async () => {
  fixture.fetch.mockImplementation(async (_url, init) => reply(JSON.parse(init.body).session_ids.length));
  const result = await batchDeleteSessionsAcrossWorkspaces(
    ["root", "physics-1", "legacy", "physics-2", "root"],
    [row("root", "", "wrong-preference"), row("physics-1", "physics", "wrong-preference"),
      row("physics-2", "physics"), row("legacy", undefined, "literature")],
  );
  expect(requests()).toEqual([
    { path: "/api/sessions/batch-delete", workspace: "", hasScope: true, method: "POST", ids: ["root"] },
    { path: "/api/sessions/batch-delete", workspace: "physics", hasScope: true, method: "POST", ids: ["physics-1", "physics-2"] },
    { path: "/api/sessions/batch-delete", workspace: "literature", hasScope: true, method: "POST", ids: ["legacy"] },
  ]);
  expect(result).toEqual({ deleted: 4, missing: 0, failed: 0, failed_ids: [] });
  expect(fixture.clear.mock.calls.flat()).toEqual(["root", "physics-1", "physics-2", "legacy"]);
  expect(fixture.changed).toHaveBeenCalledTimes(1);
});

it("splits selections larger than 200 into sequential requests", async () => {
  const rows = Array.from({ length: 201 }, (_, index) => row(`chat-${index}`, "physics"));
  let releaseFirst!: (response: Response) => void;
  fixture.fetch.mockImplementationOnce(() => new Promise<Response>(resolve => { releaseFirst = resolve; }));
  fixture.fetch.mockResolvedValueOnce(reply(1));
  const pending = batchDeleteSessionsAcrossWorkspaces(rows.map(session => session.session_id), rows);
  expect(fixture.fetch).toHaveBeenCalledTimes(1);
  expect(requests()[0].ids).toHaveLength(200);
  releaseFirst(reply(200));
  await expect(pending).resolves.toEqual({ deleted: 201, missing: 0, failed: 0, failed_ids: [] });
  expect(requests().map(request => request.ids.length)).toEqual([200, 1]);
  expect(requests()[1].ids).toEqual(["chat-200"]);
  expect(fixture.changed).toHaveBeenCalledTimes(1);
});

it("keeps refused rows selected while treating missing rows as already gone", async () => {
  // The server's count describes rows, independent of duplicate IDs in its list.
  fixture.fetch.mockResolvedValueOnce(new Response(JSON.stringify({
    deleted: 1, missing: 1, failed: 1, failed_ids: ["refused", "refused", "not-selected"],
  })));
  const result = await batchDeleteSessionsAcrossWorkspaces(
    ["refused", "deleted", "missing"], [row("refused", "a"), row("deleted", "a"), row("missing", "a")],
  );
  expect(result).toEqual({ deleted: 1, missing: 1, failed: 1, failed_ids: ["refused"] });
  expect(fixture.clear.mock.calls.flat()).toEqual(["deleted", "missing"]);
  expect(fixture.changed).toHaveBeenCalledTimes(1);
});

it("continues other workspaces after a request failure and retains only the failed group", async () => {
  fixture.fetch.mockRejectedValueOnce(new Error("Offline workspace"));
  fixture.fetch.mockResolvedValueOnce(reply(1));
  const result = await batchDeleteSessionsAcrossWorkspaces(
    ["first-a", "other", "first-b"], [row("first-a", "a"), row("first-b", "a"), row("other", "b")],
  );
  expect(requests().map(request => request.workspace)).toEqual(["a", "b"]);
  expect(result).toEqual({ deleted: 1, missing: 0, failed: 2, failed_ids: ["first-a", "first-b"] });
  expect(fixture.clear.mock.calls.flat()).toEqual(["other"]);
  expect(fixture.changed).toHaveBeenCalledTimes(1);
});

it("retains an uncertain chunk when a partial response cannot identify failed rows", async () => {
  fixture.fetch.mockResolvedValueOnce(new Response(JSON.stringify({ deleted: 1, missing: 0, failed: 1 })));
  const result = await batchDeleteSessionsAcrossWorkspaces(["a", "b"], [row("a", "scope"), row("b", "scope")]);
  expect(result).toEqual({ deleted: 0, missing: 0, failed: 2, failed_ids: ["a", "b"] });
  expect(fixture.clear).not.toHaveBeenCalled();
});

it("does not send stale or unknown IDs to a guessed store", async () => {
  fixture.fetch.mockResolvedValueOnce(reply(1));
  const result = await batchDeleteSessionsAcrossWorkspaces(["stale", "known", "stale"], [row("known", "scope")]);
  expect(requests()[0].ids).toEqual(["known"]);
  expect(result).toEqual({ deleted: 1, missing: 0, failed: 1, failed_ids: ["stale"] });
  expect(fixture.clear.mock.calls.flat()).toEqual(["known"]);
});

it("performs no request or change notification for an empty or entirely stale selection", async () => {
  await expect(batchDeleteSessionsAcrossWorkspaces([], [])).resolves.toEqual({ deleted: 0, missing: 0, failed: 0, failed_ids: [] });
  await expect(batchDeleteSessionsAcrossWorkspaces(["gone"], [])).resolves.toEqual({ deleted: 0, missing: 0, failed: 1, failed_ids: ["gone"] });
  expect(fixture.fetch).not.toHaveBeenCalled();
  expect(fixture.changed).not.toHaveBeenCalled();
});

it("does not guess a workspace for a bare id present on two loaded pages", async () => {
  const result = await batchDeleteSessionsAcrossWorkspaces(["same"], [row("same", "a"), row("same", "b")]);
  expect(result.failed_ids).toEqual(["same"]);
  expect(fixture.fetch).not.toHaveBeenCalled();
});
