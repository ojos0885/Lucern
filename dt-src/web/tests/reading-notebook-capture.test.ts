import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import type { paths } from "@/contracts/generated/api";
import { sendReadingToNotebook } from "@/lib/reading-workspace-api";

test("save to notebook posts to the backend's workspace notebook route", async t => {
  const template = "/api/reading/workspaces/{workspace_id}/notebook" satisfies keyof paths;
  const method = "post" satisfies keyof paths[typeof template];
  const exported = JSON.parse(fs.readFileSync(path.resolve("contracts/schema/openapi.json"), "utf8"));
  assert.ok(exported.paths[template][method]);
  const requests: Request[] = [];
  t.mock.method(globalThis, "fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(new URL(String(url), "http://localhost"), init);
    requests.push(request);
    return Response.json({ added: 1 });
  });
  await sendReadingToNotebook("workspace-1", ["notebook-1"], ["material-1"]);
  assert.equal(requests.length, 1);
  assert.equal(new URL(requests[0].url).pathname, template.replace("{workspace_id}", "workspace-1"));
  assert.equal(requests[0].method, method.toUpperCase());
  assert.deepEqual(await requests[0].json(), {
    notebook_ids: ["notebook-1"], material_ids: ["material-1"],
  });
});
