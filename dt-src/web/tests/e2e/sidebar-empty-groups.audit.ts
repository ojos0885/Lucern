import { expect, test, type BrowserContext, type Page, type TestInfo } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const output = process.env.EMPTY_GROUP_SCREENSHOTS;
const phase = process.env.EMPTY_GROUP_PHASE || "after";
const registrations = ["alpha", "beta"].map((id, index) => ({
  workspace_id: id, display_name: `部署验收 示例 ${index ? "B" : "A"}`, kind: "workspace",
  archived: false, follows_root: true, path: `/synthetic/${id}`, status: "ready", error: "", created_at: "2026-01-01",
}));
function makeRow(id: string, workspace: string) {
  return { id, session_id: id, title: `合成会话 ${id}`, content_workspace_id: workspace,
    created_at: 100, updated_at: 100, message_count: 2, last_message: "合成测试内容", preferences: {}, status: "completed" };
}
async function fixture(context: BrowserContext, theme: string, language: string, includeGeneral = false) {
  await mockUiRuntime(context, { theme, language });
  await context.routeWebSocket("**/ws*", socket => socket.close());
  const state = { rows: [makeRow("alpha-last", "alpha"), makeRow("beta-last", "beta")],
    registrations, deletes: [] as { workspace: string; ids: string[] }[], registrationWrites: [] as string[] };
  if (includeGeneral) state.rows.push(makeRow("general-keep", ""));
  await context.route("**/api/**", async route => {
    const request = route.request(); const url = new URL(request.url());
    if (url.pathname.startsWith("/api/settings/workspace/registrations") && request.method() !== "GET") {
      state.registrationWrites.push(`${request.method()} ${url.pathname}`);
      return route.fulfill({ status: 405, json: { detail: "Registry mutations are not part of deleting chat history" } });
    }
    if (url.pathname === "/api/settings/workspace/registrations") {
      return route.fulfill({ json: { workspaces: state.registrations } });
    }
    if (url.pathname === "/api/sessions" && request.method() === "GET") {
      const offset = Number(url.searchParams.get("offset") || 0); const limit = Number(url.searchParams.get("limit") || 200);
      return route.fulfill({ json: { sessions: state.rows.slice(offset, offset + limit) } });
    }
    if (url.pathname === "/api/sessions/batch-delete" && request.method() === "POST") {
      const workspace = url.searchParams.get("dt_workspace") || "";
      const ids = request.postDataJSON().session_ids as string[];
      state.deletes.push({ workspace, ids });
      let deleted = 0; let missing = 0;
      for (const id of ids) {
        const index = state.rows.findIndex(row => row.session_id === id && row.content_workspace_id === workspace);
        if (index < 0) missing++;
        else { state.rows.splice(index, 1); deleted++; }
      }
      return route.fulfill({ json: { deleted, missing, failed: 0, failed_ids: [] } });
    }
    return route.fallback();
  });
  return state;
}
async function open(page: Page, mobile: boolean) {
  await page.goto("/chat", { waitUntil: "domcontentloaded" });
  await page.addStyleTag({ content: "nextjs-portal { display:none!important }" });
  if (mobile) await page.getByRole("button", { name: /Open navigation|打开导航/ }).click();
}
async function confirmDelete(page: Page, language: string) {
  await page.locator("[data-batch-delete]:visible").click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: language === "zh" ? "删除" : "Delete", exact: true }).click();
  await expect(dialog).toHaveCount(0);
}
async function capture(page: Page, info: TestInfo, name: string, state: unknown) {
  const groups = await page.locator('[data-group-id^="workspace:"]').evaluateAll(nodes => nodes.map(node => ({ id: node.getAttribute("data-group-id"), text: node.textContent })));
  const json = JSON.stringify({ state, visibleWorkspaceGroups: groups }, null, 2);
  if (output) {
    await mkdir(output, { recursive: true });
    await writeFile(path.join(output, `${phase}-${name}.json`), json, "utf8");
    await page.screenshot({ path: path.join(output, `${phase}-${name}.png`), animations: "disabled" });
  }
  await info.attach(name, { body: json, contentType: "application/json" });
}
for (const [name, theme, width, language] of [
  ["desktop-snow", "snow", 1440, "en"], ["desktop-glacier", "glacier", 1440, "zh"], ["mobile-glacier", "glacier", 390, "zh"],
] as const) {
  test(`deleting final chats removes empty workspace headings / ${name}`, async ({ browser }, info) => {
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 1000 } });
    const state = await fixture(context, theme, language); const page = await context.newPage();
    try {
      await open(page, width === 390);
      await expect(page.locator('[data-group-id^="workspace:"]')).toHaveCount(2);
      await page.locator("[data-batch-manage]").click();
      await page.locator("[data-batch-select-all]").click();
      await confirmDelete(page, language);
      await expect.poll(() => state.rows.length).toBe(0);
      await expect(page.locator('[data-group-id^="workspace:"]')).toHaveCount(0);
      await expect(page.locator("[data-batch-manage]")).toHaveCount(0);
      await capture(page, info, `${name}-deleted`, state);
      await open(page, width === 390);
      await expect(page.locator('[data-group-id^="workspace:"]')).toHaveCount(0);
      await expect(page.locator(".dt-app-sidebar")).toContainText(language === "zh" ? "暂无对话" : "No conversations yet");
      await capture(page, info, `${name}-reloaded`, state);
      state.rows.push(makeRow("alpha-new", "alpha"));
      await open(page, width === 390);
      await expect(page.locator('[data-group-id="workspace:alpha"]')).toBeVisible();
      await expect(page.locator('[data-group-id="workspace:beta"]')).toHaveCount(0);
      await expect(page.locator('[data-group-id="workspace:alpha"]')).toContainText("合成会话 alpha-new");
      expect(state.registrationWrites).toEqual([]);
      expect(state.registrations).toHaveLength(2);
      await capture(page, info, `${name}-new-chat`, state);
    } finally { await capture(page, info, name, state); await context.close(); }
  });
}

test("deleting one workspace's last chat preserves other chats and registrations", async ({ page, context }, info) => {
  const state = await fixture(context, "glacier", "en", true);
  await open(page, false);
  await page.locator("[data-batch-manage]").click();
  await page.locator('[data-batch-row="alpha-last"] [role="checkbox"]').click();
  await confirmDelete(page, "en");
  await expect(page.locator('[data-group-id="workspace:alpha"]')).toHaveCount(0);
  await expect(page.locator('[data-group-id="workspace:beta"]')).toContainText("合成会话 beta-last");
  await expect(page.locator('[data-group-id="recent:unassigned"]')).toContainText("合成会话 general-keep");
  expect(state.rows.map(row => row.session_id)).toEqual(["beta-last", "general-keep"]);
  expect(state.deletes).toEqual([{ workspace: "alpha", ids: ["alpha-last"] }]);
  expect(state.registrationWrites).toEqual([]);
  expect(state.registrations).toHaveLength(2);
  await capture(page, info, "partial-groups", state);
});
