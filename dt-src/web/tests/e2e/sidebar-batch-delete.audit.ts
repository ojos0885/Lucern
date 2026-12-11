import { expect, test, type BrowserContext, type Page, type TestInfo } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const output = process.env.SIDEBAR_SCREENSHOTS;
const phase = process.env.SIDEBAR_PHASE || "after";
const initialRows = [
  { session_id: "sidebar-root", content_workspace_id: "", title: "根目录对话 Root" },
  { session_id: "sidebar-physics", content_workspace_id: "physics", title: "物理对话 Physics" },
  { session_id: "sidebar-chemistry", content_workspace_id: "chemistry", title: "化学对话 Chemistry" },
  { session_id: "sidebar-physics-two", content_workspace_id: "physics", title: "第二个物理对话 Physics II" },
].map((row, index) => ({ ...row, id: row.session_id, created_at: 100 - index, updated_at: 100 - index,
  message_count: 2, last_message: "合成测试会话", preferences: {}, status: "completed" }));

async function fixture(context: BrowserContext, theme: string, language = "en") {
  await mockUiRuntime(context, { theme, language });
  await context.routeWebSocket("**/ws*", socket => socket.close());
  const state = { rows: [...initialRows], calls: [] as { workspace: string; ids: string[]; status: number; result?: unknown }[], failIds: new Set<string>(), failScopes: new Set<string>() };
  await context.route("**/api/**", async route => {
    const request = route.request(); const url = new URL(request.url());
    if (url.pathname === "/api/sessions" && request.method() === "GET") {
      const offset = Number(url.searchParams.get("offset") || 0); const limit = Number(url.searchParams.get("limit") || 200);
      return route.fulfill({ json: { sessions: state.rows.slice(offset, offset + limit) } });
    }
    if (url.pathname === "/api/sessions/batch-delete" && request.method() === "POST") {
      const workspace = url.searchParams.get("dt_workspace") || "";
      const ids = request.postDataJSON().session_ids as string[];
      if (state.failScopes.has(workspace)) {
        state.calls.push({ workspace, ids, status: 503 });
        return route.fulfill({ status: 503, json: { detail: "Synthetic temporary failure" } });
      }
      let deleted = 0; let missing = 0; const failed_ids: string[] = [];
      for (const id of ids) {
        const index = state.rows.findIndex(row => row.session_id === id && row.content_workspace_id === workspace);
        if (index < 0) missing++;
        else if (state.failIds.has(id)) failed_ids.push(id);
        else { state.rows.splice(index, 1); deleted++; }
      }
      const result = { deleted, missing, failed: failed_ids.length, failed_ids };
      state.calls.push({ workspace, ids, status: 200, result });
      return route.fulfill({ json: result });
    }
    return route.fallback();
  });
  return state;
}

async function openManage(page: Page, mobile: boolean) {
  await page.goto("/chat", { waitUntil: "domcontentloaded" });
  await page.addStyleTag({ content: "nextjs-portal { display:none!important }" });
  if (mobile) await page.getByRole("button", { name: /Open navigation|打开导航/ }).click();
  await page.locator("[data-batch-manage]").click();
  await expect(page.locator("[data-batch-row]")).toHaveCount(4);
  await page.locator("[data-batch-select-all]").click();
}
async function askDelete(page: Page) {
  await page.locator("[data-batch-delete]:visible").click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toBeVisible();
  return dialog;
}
async function capture(page: Page, info: TestInfo, name: string, state: unknown) {
  const json = JSON.stringify(state, (_key, value) => value instanceof Set ? [...value] : value, 2);
  if (output) {
    await mkdir(output, { recursive: true });
    await writeFile(path.join(output, `${phase}-${name}.json`), json, "utf8");
    await page.screenshot({ path: path.join(output, `${phase}-${name}.png`), animations: "disabled" });
  }
  await info.attach(name, { body: json, contentType: "application/json" });
}

for (const [name, theme, width, language] of [
  ["desktop-snow", "snow", 1440, "en"], ["desktop-glacier", "glacier", 1440, "zh"], ["mobile-glacier", "glacier", 390, "en"],
] as const) {
  test(`cross-workspace selection deletes every selected session / ${name}`, async ({ browser }, info) => {
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 1000 } });
    const state = await fixture(context, theme, language); const page = await context.newPage();
    try {
      await openManage(page, width === 390);
      const dialog = await askDelete(page);
      await dialog.getByRole("button", { name: language === "zh" ? "删除" : "Delete", exact: true }).click();
      await expect(dialog).toHaveCount(0);
      await expect.poll(() => state.rows.length).toBe(0);
      expect(state.calls.map(call => call.workspace).sort()).toEqual(["", "chemistry", "physics"]);
      expect(state.calls.every(call => (call.result as { missing: number }).missing === 0)).toBe(true);
      await expect(page.locator("[data-batch-row]")).toHaveCount(0);
    } finally { await capture(page, info, name, state); await context.close(); }
  });
}

test("cancel sends no request; partial failure stays selected and retries only failed items", async ({ page, context }, info) => {
  const state = await fixture(context, "glacier"); state.failIds.add("sidebar-chemistry");
  await openManage(page, false);
  let dialog = await askDelete(page);
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  expect(state.calls).toHaveLength(0);
  await expect(page.locator("[data-batch-select-all]")).toHaveAttribute("aria-checked", "true");
  dialog = await askDelete(page);
  await dialog.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator("[data-batch-row]")).toHaveCount(1);
  await expect(page.locator("[data-batch-header]").getByRole("alert")).toContainText("could not be deleted");
  await expect(page.locator('[data-batch-row="sidebar-chemistry"] [role="checkbox"]')).toHaveAttribute("aria-checked", "true");
  await capture(page, info, "partial-failure", state);
  state.failIds.clear(); const before = state.calls.length;
  dialog = await askDelete(page);
  await dialog.getByRole("button", { name: "Delete", exact: true }).click();
  await expect.poll(() => state.rows.length).toBe(0);
  expect(state.calls.slice(before)).toMatchObject([{ workspace: "chemistry", ids: ["sidebar-chemistry"] }]);
  await capture(page, info, "partial-retry", state);
});

test("a workspace request failure remains visible and can be retried without repeating successful deletes", async ({ page, context }, info) => {
  const state = await fixture(context, "snow"); state.failScopes.add("physics");
  await openManage(page, false);
  let dialog = await askDelete(page);
  await dialog.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator("[data-batch-header]").getByRole("alert")).toContainText("could not be deleted");
  await expect(page.locator("[data-batch-row]")).toHaveCount(2);
  await expect(page.locator('[data-batch-row] [role="checkbox"][aria-checked="true"]')).toHaveCount(2);
  await capture(page, info, "request-failure", state);
  state.failScopes.clear(); const before = state.calls.length;
  dialog = await askDelete(page);
  await dialog.getByRole("button", { name: "Delete", exact: true }).click();
  await expect.poll(() => state.rows.length).toBe(0);
  expect(state.calls.slice(before)).toMatchObject([{ workspace: "physics", ids: ["sidebar-physics", "sidebar-physics-two"] }]);
  await capture(page, info, "request-retry", state);
});
