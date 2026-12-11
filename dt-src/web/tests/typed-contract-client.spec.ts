import { afterEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "@/shared/api/typed-client";
import { requestJson } from "@/shared/api/client";

describe("typed JSON operations", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("encodes route segments and workspace selection and sends the published body", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      material_id: "a/b", document_id: "d1", knowledge_base: "math", embedded: 0, reused: 1, mode: "reuse",
    })));
    vi.stubGlobal("fetch", fetch);
    const result = await apiRequest("post", "/api/reading/materials/{material_id}/knowledge-bases", {
      path: { material_id: "a/b" },
      workspaceId: "lab one",
      body: { knowledge_base: "math" },
    });
    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/reading/materials/a%2Fb/knowledge-bases?dt_workspace=lab+one");
    expect(options.method).toBe("POST");
    expect(options.credentials).toBe("include");
    expect(options.headers.get("Content-Type")).toBe("application/json");
    expect(JSON.parse(options.body)).toEqual({ knowledge_base: "math" });
    expect(result.reused).toBe(1);
  });

  it("preserves zero and false query values and a caller-supplied AbortSignal", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{"captures":[],"lamport_hwm":0,"blobs":{"blob_count":0,"total_bytes":0}}'));
    vi.stubGlobal("fetch", fetch);
    const signal = new AbortController().signal;
    const data = await apiRequest("get", "/api/sync/captures", {
      query: { since_lamport: 0, include_deleted: false }, workspaceId: "", signal,
    });
    const [url, options] = fetch.mock.calls[0];
    const params = new URL(url, "http://localhost").searchParams;
    expect(Object.fromEntries(params)).toEqual({ since_lamport: "0", include_deleted: "false", dt_workspace: "" });
    expect(options.signal).toBe(signal);
    expect(options.body).toBeUndefined();
    expect(data.captures).toEqual([]);
  });

  it("preserves the normalized status, scope and correlation ID on a server failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"detail":"Collection is read only"}', {
      status: 403, headers: { "X-Correlation-ID": "req-18" },
    })));
    await expect(apiRequest("get", "/api/settings/usage", { query: { year: 2024 }, scope: "settings" }))
      .rejects.toMatchObject({ message: "Collection is read only", appError: {
        code: "http_403", scope: "settings", status: 403, correlationId: "req-18",
      } });
  });

  it("reads a JSON string response and rejects plain text on a JSON route", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response('"study"')).mockResolvedValueOnce(new Response("study")));
    await expect(requestJson<string>("/test")).resolves.toBe("study");
    await expect(requestJson<string>("/test")).rejects.toMatchObject({ code: "invalid_response" });
  });
});

// tsc checks these assertions without submitting requests or accepting untyped paths.
export function checkContractTypes() {
  // @ts-expect-error The operation is GET.
  void apiRequest("put", "/api/auth/status");
  // @ts-expect-error Only published paths belong to the browser client.
  void apiRequest("get", "/api/reading/missing-contract");
  // @ts-expect-error The material identifier is a required path parameter.
  void apiRequest("post", "/api/reading/materials/{material_id}/knowledge-bases", { body: { knowledge_base: "math" } });
  // @ts-expect-error Mounting a collection requires its JSON body.
  void apiRequest("post", "/api/reading/materials/{material_id}/knowledge-bases", { path: { material_id: "a" } });
  // @ts-expect-error The model accepts a collection name.
  void apiRequest("post", "/api/reading/materials/{material_id}/knowledge-bases", { path: { material_id: "a" }, body: { knowledge_base: 7 } });
  // @ts-expect-error A numeric query cannot be supplied as a string.
  void apiRequest("get", "/api/settings/usage", { query: { year: "2024" } });
}
