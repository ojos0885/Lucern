import { sourceModuleInventory } from "./fixtures/modules";
import { emptyLearningIndex } from "./fixtures/learning-index";
import { expect, test, type Locator } from "@playwright/test";
import { jsPDF } from "jspdf";
import { emptyTaskBoard } from "./fixtures/task-board";

const MATERIAL_ID = "dddddddddddddddd";
const WORKSPACE_ID = "pdf-resize-workspace";
const SESSION_ID = "pdf-resize-session";
const PAGE_COUNT = 582;

function pdfFixture(): Buffer {
  const document = new jsPDF({ format: "a4" });
  for (let locator = 1; locator <= PAGE_COUNT; locator += 1) {
    if (locator > 1) document.addPage();
    document.text(`Resize regression page ${locator}`, 20, 30);
  }
  return Buffer.from(document.output("arraybuffer"));
}

const pdfBytes = pdfFixture();
const material = {
  material_id: MATERIAL_ID,
  content_id: MATERIAL_ID,
  filename: "resize-regression.pdf",
  title: "PDF resize regression",
  source_kind: "file",
  source_url: "",
  unit: "page",
  unit_count: PAGE_COUNT,
  mime: "application/pdf",
  render_mode: "pdf",
  has_raw_view: true,
  status: "ready",
  progress: 0,
  cover_url: "",
  error_code: "",
  error_detail: "",
  byte_size: pdfBytes.length,
  size_bytes: pdfBytes.length,
  char_count: 1000,
  created_at: 1,
  updated_at: 2,
  last_opened_at: 2,
  collections: [],
  annotation_count: 0,
  outline: [],
  outline_text: "",
  unit_refs: [],
};

test.beforeEach(async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/modules") return route.fulfill({ json: sourceModuleInventory });
    const json = (payload: unknown) => route.fulfill({ json: payload });
    if (path === "/api/task-board") return json(emptyTaskBoard);
    if (path === "/api/auth/status") {
      return json({ enabled: false, authenticated: true });
    }
    if (path === "/api/settings/ui") return json({ language: "en" });
    if (path === "/api/dashboard/suggestions") {
      return json({ suggestions: [], stale: false });
    }
    if (path === "/api/settings/llm-options") {
      return json({
        active: { profile_id: "p", model_id: "m" },
        options: [
          {
            profile_id: "p",
            model_id: "m",
            profile_name: "Profile",
            model_name: "Model",
            model: "model",
            provider: "provider",
            is_active_default: true,
          },
        ],
      });
    }
    if (path === "/api/dashboard/learning-index") return json(emptyLearningIndex);
    if (path === "/api/partners" || path === "/api/partner-groups")
      return json([]);
    if (path === "/api/sessions") return json({ sessions: [] });
    if (path === `/api/sessions/${SESSION_ID}`) {
      return json({
        id: SESSION_ID,
        session_id: SESSION_ID,
        title: material.title,
        created_at: 1,
        updated_at: 2,
        status: "idle",
        preferences: { capability: "immersive_reading" },
        active_turns: [],
        messages: [],
      });
    }
    if (path === `/api/reading/workspaces/${WORKSPACE_ID}`) {
      return json({
        workspace: {
          workspace_id: WORKSPACE_ID,
          title: material.title,
          description: "",
          active_material_id: MATERIAL_ID,
          created_at: 1,
          updated_at: 2,
          tabs: [
            {
              material,
              tab_order: 0,
              pinned: false,
              opened: true,
              added_at: 1,
            },
          ],
        },
        sessions: [],
      });
    }
    if (path === `/api/reading/workspaces/${WORKSPACE_ID}/sessions`) {
      return json({ sessions: [] });
    }
    if (path === "/api/reading/supported-formats") {
      return json({
        extensions: [".pdf"],
        max_bytes: 1024 * 1024,
        raw_view_extensions: [".pdf"],
      });
    }
    if (path === "/api/reading/extensions" || path.endsWith("/annotations"))
      return json([]);
    if (path === "/api/reading/materials") return json([material]);
    if (path === `/api/reading/materials/${MATERIAL_ID}`) return json(material);
    if (path === `/api/reading/materials/${MATERIAL_ID}/render`) {
      return route.fulfill({ contentType: "application/pdf", body: pdfBytes });
    }
    if (path.endsWith("/position"))
      return json({ locator: 1, source_anchor: "" });
    const unit = /\/units\/(\d+)$/.exec(path);
    if (unit) {
      return json({
        locator: Number(unit[1]),
        unit: "page",
        text: `Resize regression page ${unit[1]}`,
      });
    }
    return json({});
  });
});

async function withinPage(root: Locator, locator: number): Promise<number> {
  return root.evaluate((element, pageNumber) => {
    const page = element.querySelector<HTMLElement>(
      `[data-reader-unit="${pageNumber}"]`,
    )!;
    const pageRect = page.getBoundingClientRect();
    return (
      (element.getBoundingClientRect().top - pageRect.top) / pageRect.height
    );
  }, locator);
}

test("keeps the reading point when annotations toggle and the window resizes", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/learning/reading/${WORKSPACE_ID}/sessions/${SESSION_ID}`, {
    waitUntil: "domcontentloaded",
  });
  const root = page.locator(".dt-reader-scroll").filter({ has: page.locator("[data-reader-unit]") });
  await expect(root).toBeVisible();
  await expect(root.locator('[data-reader-unit="1"] .textLayer')).toContainText(
    "Resize regression page 1",
  );
  // With discussion open the navigator floats above the page. Start in
  // focus mode so toggling annotations really changes the PDF viewport.
  await page.getByRole("radio", { name: "Focus on document", exact: true }).click();
  await page
    .getByRole("button", { name: "Outline · Expand contents", exact: true })
    .click();
  await page.getByRole("tab", { name: "Annotations", exact: true }).click();

  // The target DOM node is mounted only after its viewport is reached.
  await root.evaluate((element) => {
    const first = element.querySelector<HTMLElement>('[data-reader-unit="1"]')!;
    const second = element.querySelector<HTMLElement>('[data-reader-unit="2"]')!;
    element.scrollTop +=
      first.getBoundingClientRect().top - element.getBoundingClientRect().top +
      98 * (second.getBoundingClientRect().top - first.getBoundingClientRect().top);
  });
  await expect(root.locator('[data-reader-unit="99"]')).toHaveCount(1);
  await root.evaluate((element) => {
    const target = element.querySelector<HTMLElement>(
      '[data-reader-unit="99"]',
    )!;
    const rect = target.getBoundingClientRect();
    element.scrollTop +=
      rect.top - element.getBoundingClientRect().top + rect.height * 0.3;
  });
  await expect(
    root.locator('[data-reader-unit="99"] .textLayer'),
  ).toContainText("Resize regression page 99");
  await expect.poll(() => withinPage(root, 99)).toBeCloseTo(0.3, 2);

  for (const control of ["Close contents", "Outline · Expand contents"]) {
    const beforeWidth = await root
      .locator('[data-reader-unit="99"]')
      .evaluate((element) => element.getBoundingClientRect().width);
    await page.getByRole("button", { name: control, exact: true }).click();
    await expect
      .poll(() =>
        root
          .locator('[data-reader-unit="99"]')
          .evaluate((element) => element.getBoundingClientRect().width),
      )
      .not.toBe(beforeWidth);
    await expect.poll(() => withinPage(root, 99)).toBeCloseTo(0.3, 2);
  }

  for (const width of [1200, 1600, 1440]) {
    const beforeWidth = await root
      .locator('[data-reader-unit="99"]')
      .evaluate((element) => element.getBoundingClientRect().width);
    await page.setViewportSize({ width, height: 900 });
    await expect
      .poll(() =>
        root
          .locator('[data-reader-unit="99"]')
          .evaluate((element) => element.getBoundingClientRect().width),
      )
      .not.toBe(beforeWidth);
    await expect.poll(() => withinPage(root, 99)).toBeCloseTo(0.3, 2);
  }
  await expect(
    root.locator('[data-reader-unit="99"] .textLayer'),
  ).toContainText("Resize regression page 99");
});

// Exercise pdf.js itself. A painted marker without visible ink would still be
// a blank page, so inspect the very first frame when the canvas is reattached.
test("a quick 1 → 4 → 1 reversal restores ink and selectable text with at most three canvases", async ({ page }) => {
  await page.goto(`/learning/reading/${WORKSPACE_ID}/sessions/${SESSION_ID}`);
  const root = page.locator(".dt-reader-scroll").filter({ has: page.locator("[data-reader-unit]") });
  const first = root.locator('[data-reader-unit="1"]');
  const paper = "[data-reader-page-box] > canvas";
  await expect(first.locator(paper)).toHaveAttribute("data-reader-pdf-painted", "true");
  await expect(first.locator(".textLayer")).toContainText("Resize regression page 1");
  await root.evaluate((element) => {
    const fourth = element.querySelector('[data-reader-unit="4"]')!;
    element.scrollTop += fourth.getBoundingClientRect().top - element.getBoundingClientRect().top;
  });
  await expect(root.locator('[data-reader-unit="4"] ' + paper)).toHaveAttribute("data-reader-pdf-painted", "true");
  await expect(first).toBeAttached();
  await expect(first.locator("canvas")).toHaveCount(0);
  await expect(first.locator(".textLayer")).toContainText("Resize regression page 1");
  expect(await root.locator(paper).count()).toBeLessThanOrEqual(3);

  const ink = await root.evaluate((element) => new Promise<boolean>((resolve) => {
    const unit = element.querySelector('[data-reader-unit="1"]')!;
    const observer = new MutationObserver(() => {
      const canvas = unit.querySelector<HTMLCanvasElement>("[data-reader-page-box] > canvas");
      if (!canvas) return;
      observer.disconnect();
      clearTimeout(timeout);
      const ctx = canvas.getContext("2d");
      if (!ctx || !canvas.width || !canvas.height) return resolve(false);
      // A4 test text starts 30 mm from the top.
      const pixels = ctx.getImageData(0, 0, canvas.width, Math.ceil(canvas.height / 5)).data;
      resolve(pixels.some((v, i) => i % 4 === 0 && v < 200 && pixels[i + 3] > 230));
    });
    const timeout = window.setTimeout(() => { observer.disconnect(); resolve(false); }, 5_000);
    observer.observe(unit, { childList: true, subtree: true });
    element.scrollTop = 0;
  }));
  expect(ink).toBe(true);
  await expect(first.locator(paper)).toHaveAttribute("data-reader-pdf-painted", "true");
  const selected = await first.locator(".textLayer span").first().evaluate((span) => {
    const range = document.createRange();
    range.selectNodeContents(span);
    const selection = getSelection()!;
    selection.removeAllRanges();
    selection.addRange(range);
    return selection.toString();
  });
  expect(selected).toContain("Resize regression page 1");
  const before = await first.locator("canvas").evaluate((canvas) => (canvas as HTMLCanvasElement).width);
  await root.dispatchEvent("wheel", { ctrlKey: true, deltaY: -100 });
  await expect.poll(() => first.locator("canvas").evaluate((canvas) => (canvas as HTMLCanvasElement).width)).toBeGreaterThan(before);
  await expect(first.locator(".textLayer")).toContainText("Resize regression page 1");
});

test("rapid scrolling across 582 pages never strands the paint queue", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 800 });
  await page.addInitScript(() => {
    Object.defineProperty(window, "deeptutorDesktop", {
      value: Object.freeze({ platform: "win32", hasTitleBarOverlay: true }),
    });
  });
  await page.goto(`/learning/reading/${WORKSPACE_ID}/sessions/${SESSION_ID}`);
  const root = page.locator(".dt-reader-scroll").filter({ has: page.locator("[data-reader-unit]") });
  const painted = (unit: number) =>
    root.locator(`[data-reader-unit="${unit}"] [data-reader-page-box] > canvas[data-reader-pdf-painted="true"]`);
  await expect(painted(1)).toBeVisible();
  const bar = page.locator(".reading-v2 > header");
  await expect(bar).toHaveCSS("padding-inline-end", "144px");
  const rightGap = await bar.evaluate((header) => {
    const controls = Array.from(header.querySelectorAll("button, input, a"));
    return innerWidth - Math.max(...controls.map((el) => el.getBoundingClientRect().right));
  });
  expect(rightGap).toBeGreaterThanOrEqual(144);
  for (const destination of [PAGE_COUNT, 1]) {
    const peak = await root.evaluate(async (el, forward) => {
      const maximum = el.scrollHeight - el.clientHeight;
      let count = 0;
      for (let step = 1; step <= 20; step++) {
        el.scrollTop = maximum * (forward ? step / 20 : 1 - step / 20);
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        count = Math.max(count, el.querySelectorAll("[data-reader-page-box] > canvas").length);
      }
      return count;
    }, destination === PAGE_COUNT);
    expect(peak).toBeLessThanOrEqual(3);
    await expect(painted(destination)).toBeInViewport();
    await expect(root.locator(`[data-reader-unit="${destination}"] .textLayer`))
      .toContainText(`Resize regression page ${destination}`);
  }
});

test("a distant citation, paper themes and adaptive dark ink keep annotations and text independent", async ({ page }) => {
  const locator = 570;
  const quote = `Resize regression page ${locator}`;
  await page.route(`**/api/reading/materials/${MATERIAL_ID}/annotations*`, (route) =>
    route.fulfill({ json: [{
      annotation_id: "kept", locator, kind: "highlight", color: "yellow", quote,
      note: "A user mark", author: "user", rects: [[0.1, 0.16, 0.36, 0.19]],
      source_anchor: "", created_at: 1, updated_at: 1,
    }] }),
  );
  const params = new URLSearchParams({ unit: String(locator), material: MATERIAL_ID, quote });
  await page.goto(`/learning/reading/${WORKSPACE_ID}/sessions/${SESSION_ID}?${params}`, {
    waitUntil: "domcontentloaded",
  });
  const sheet = page.locator(`[data-reader-unit="${locator}"]`);
  await expect(sheet.locator("[data-dt-flash-mode]").first()).toBeAttached();
  const canvas = sheet.locator("[data-reader-page-box] > canvas[data-reader-pdf-painted]");
  const mark = sheet.locator('[data-reader-annotation="kept"]');
  await expect(canvas).toBeVisible();
  await expect(mark).toBeVisible();
  await expect(sheet.locator(".textLayer")).toContainText(quote);
  const ink = (mode: string, preference: string) => canvas.evaluate((el, [theme, ink]) => {
    document.documentElement.dataset.themeMode = theme;
    document.documentElement.dataset.pdfInk = ink;
    return getComputedStyle(el).filter;
  }, [mode, preference]);
  expect(await ink("light", "adaptive")).toBe("none");
  expect(await ink("dark", "paper")).toBe("none");
  expect(await ink("dark", "adaptive")).toContain("invert(");
  await page.locator(".reading-v2 > header").getByRole("button", { name: "More", exact: true }).click();
  const theme = page.getByRole("menuitemcheckbox", { name: /Paper & ink/ });
  for (const [paper, filter] of [["sepia", "sepia("], ["night", "invert("], ["auto", "none"]]) {
    await theme.click();
    await expect(sheet).toHaveAttribute("data-reader-theme", paper);
    const manual = await ink("light", "paper");
    expect(manual).toContain(filter);
    const adaptive = await ink("dark", "adaptive");
    if (paper !== "auto") expect(adaptive).toBe(manual);
    else expect(adaptive).toContain("invert(");
    for (const layer of [sheet, sheet.locator("[data-reader-page-box]"), sheet.locator(".textLayer"), mark]) {
      await expect(layer).toHaveCSS("filter", "none");
    }
  }
  await page.keyboard.press("Escape");
  await mark.click();
  await expect(page.getByRole("region", { name: "Annotation actions" })).toContainText("A user mark");
});
