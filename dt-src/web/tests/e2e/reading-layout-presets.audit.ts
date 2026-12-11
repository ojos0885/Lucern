import { expect, test, type BrowserContext } from "@playwright/test";
import path from "node:path";
import { mkdir } from "node:fs/promises";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const WORKSPACE = "ui-layout-fixture";
const MATERIAL = "cccccccccccccccc";
const TITLE = "函数与变化 · 阅读示例";
const PASSAGE = "函数描述两个量之间的对应关系。观察输入的变化，可以理解输出如何随之改变。";

async function mockReadingLayout(context: BrowserContext) {
  await mockUiRuntime(context, { theme: "snow", language: "zh" });
  await context.routeWebSocket("**/ws*", (socket) => socket.close());
  const material = {
    material_id: MATERIAL, content_id: MATERIAL, filename: "函数与变化.md",
    title: TITLE, source_kind: "file", source_url: "", mime: "text/markdown",
    render_mode: "text", cover_url: "", duration_seconds: 0, status: "ready",
    progress: 100, error_code: "", error_detail: "", created_at: 1,
    updated_at: 2, last_opened_at: 2, size_bytes: 800, unit_count: 1, collections: [],
    unit: "section", byte_size: 800, char_count: 200, has_raw_view: false,
    revision: 1, annotation_count: 0, outline: [], outline_text: "", unit_refs: [],
  };
  const workspace = {
    workspace_id: WORKSPACE, title: TITLE, description: "合成教材界面验收",
    active_material_id: MATERIAL, created_at: 1, updated_at: 2,
    tabs: [{ material, tab_order: 0, pinned: false, opened: true, added_at: 1 }],
  };
  await context.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const json = (payload: unknown) => route.fulfill({ status: 200, json: payload });
    if (pathname === `/api/reading/workspaces/${WORKSPACE}`) return json({ workspace, sessions: [] });
    if (pathname === `/api/reading/workspaces/${WORKSPACE}/sessions`) return json({ sessions: [] });
    if (pathname === "/api/reading/materials") return json([material]);
    if (pathname === `/api/reading/materials/${MATERIAL}`) return json(material);
    if (pathname === `/api/reading/materials/${MATERIAL}/units/1`) {
      return json({ locator: 1, unit: "section", text: `# 函数与变化\n\n${PASSAGE}\n\n## 从一个例子开始\n\n设每本练习册的价格为 5 元，购买数量为 x，总价为 y，那么 y = 5x。\n\n当 x 从 2 增加到 3 时，总价从 10 元增加到 15 元。\n\n## 想一想\n\n数量增加一倍时，总价如何变化？先写出你的判断，再查看例子。` });
    }
    if (pathname.endsWith("/annotations") || pathname.endsWith("/bookmarks") || pathname === "/api/reading/extensions") return json([]);
    if (pathname.endsWith("/position")) return json({ locator: 1, progress: 0, updated_at: 2 });
    if (pathname === "/api/reading/supported-formats") return json({ extensions: [".md"], max_bytes: 1024, raw_view_extensions: [] });
    if (pathname.includes("/ask-hint")) return json({ hint: "可以询问这段教材的含义。" });
    return route.fallback();
  });
}

for (const [name, viewport] of [
  ["desktop", { width: 1440, height: 1000 }],
  ["mobile", { width: 390, height: 844 }],
] as const) {
  test(`Chinese reading layout presets remain usable on ${name}`, async ({ browser }, testInfo) => {
    const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
    const page = await context.newPage();
    await mockReadingLayout(context);
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    await page.goto(`/learning/reading/${WORKSPACE}`, { waitUntil: "domcontentloaded" });
    await page.addStyleTag({ content: "nextjs-portal { display: none !important; }" });
    const workspace = page.locator("[data-reading-workspace]");
    const passage = workspace.locator("article").filter({ hasText: PASSAGE });
    await expect(workspace).toBeVisible();
    await expect(passage).toBeVisible();

    const choose = async (label: string) => {
      await workspace.getByRole("button", { name: "更多", exact: true }).click();
      const menu = page.getByRole("menu", { name: "更多", exact: true });
      for (const option of ["阅读布局", "阅读与讨论", "专注阅读"]) {
        await expect(menu.getByRole("button", { name: option, exact: true })).toBeVisible();
      }
      await menu.getByRole("button", { name: label, exact: true }).click();
      await expect(menu).toBeHidden();
    };
    const screenshot = async (preset: string) => {
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width + 1);
      const file = `reading-presets-zh-${name}-${preset}.png`;
      await expect(page).toHaveScreenshot(file, {
        animations: "disabled",
        caret: "hide",
      });
      const output = process.env.UI_UPGRADE_SCREENSHOTS;
      if (output) {
        await mkdir(output, { recursive: true });
        await page.screenshot({ path: path.join(output, file) });
      }
      await testInfo.attach(file, { body: await page.screenshot(), contentType: "image/png" });
    };

    await choose("阅读布局");
    await expect(passage).toBeVisible();
    await expect(page.locator("[data-reading-composer]")).toHaveCount(0);
    if (name === "desktop") await expect(workspace.getByRole("separator", { name: "调整目录宽度" })).toBeVisible();
    else await expect(workspace.getByRole("separator")).toHaveCount(0);
    await screenshot("reading");

    await choose("阅读与讨论");
    await expect(page.locator("[data-reading-composer]")).toBeVisible();
    if (name === "desktop") {
      await expect(passage).toBeVisible();
      await expect(workspace.getByRole("separator")).toHaveCount(1);
    } else {
      await expect(workspace.getByRole("button", { name: "关闭面板" })).toBeVisible();
      await expect(workspace.getByRole("separator")).toHaveCount(0);
    }
    await screenshot("discussion");

    await choose("专注阅读");
    await expect(passage).toBeVisible();
    await expect(page.locator("[data-reading-composer]")).toHaveCount(0);
    await expect(workspace.getByRole("separator")).toHaveCount(0);
    await screenshot("focus");
    expect(pageErrors).toEqual([]);
    await context.close();
  });
}
