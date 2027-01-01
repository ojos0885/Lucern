import { expect, test, type BrowserContext } from "@playwright/test";
import { deflateSync } from "node:zlib";
import { jsPDF } from "jspdf";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const PDF_WORKSPACE_ID = "r45-pdf-workspace";
const PDF_SESSION_ID = "r45-pdf-session";
const PDF_MATERIAL_ID = "f45f45f45f45f451";

const MD_WORKSPACE_ID = "r45-md-workspace";
const MD_SESSION_ID = "r45-md-session";
const MD_MATERIAL_ID = "f45f45f45f45f452";

function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i += 1) {
    crc ^= bytes[i];
    for (let bit = 0; bit < 8; bit += 1) {
      crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function pngChunk(type: string, data: Uint8Array): Buffer {
  const typeBytes = Buffer.from(type, "ascii");
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const body = Buffer.concat([typeBytes, Buffer.from(data)]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body), 0);
  return Buffer.concat([len, body, crc]);
}

/** Deterministic valid RGBA PNG fixture (no external test asset required). */
function makePngBytes(width: number, height: number): Buffer {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // RGBA
  const raw = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y += 1) {
    const rowStart = y * (width * 4 + 1);
    raw[rowStart] = 0;
    for (let x = 0; x < width; x += 1) {
      const px = rowStart + 1 + x * 4;
      raw[px] = 36;
      raw[px + 1] = 84;
      raw[px + 2] = 160;
      raw[px + 3] = 255;
    }
  }
  const idat = deflateSync(raw);
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", idat),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

function makePdfFixture(): Buffer {
  const doc = new jsPDF({ format: "a4" });
  // Place text and an embedded figure inside generous margins (~25%..75% horizontal span)
  // so both operator-list image hotspots and Fit text margin trimming activate on real pdf.js.
  doc.text("Probability Distribution Figure", 58, 42);
  doc.addImage(makePngBytes(48, 48), "PNG", 58, 60, 88, 70);
  return Buffer.from(doc.output("arraybuffer"));
}

const pdfBytes = makePdfFixture();

const IMG_ONE_BYTES = makePngBytes(64, 40);
const IMG_TWO_BYTES = makePngBytes(40, 64);

async function installReadingMediaRoutes(context: BrowserContext) {
  await mockUiRuntime(context, { theme: "light", language: "en" });

  const pdfMaterial = {
    material_id: PDF_MATERIAL_ID,
    content_id: PDF_MATERIAL_ID,
    filename: "r45-figure-paper.pdf",
    title: "R45 Figure Paper",
    source_kind: "file",
    source_url: "",
    unit: "page",
    unit_count: 1,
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
    char_count: 200,
    created_at: 1,
    updated_at: 2,
    last_opened_at: 2,
    collections: [],
    annotation_count: 0,
    outline: [{ title: "1. Introduction", locator: 1 }],
    outline_text: "1. Introduction",
    unit_refs: [],
  };

  const mdMaterial = {
    material_id: MD_MATERIAL_ID,
    content_id: MD_MATERIAL_ID,
    filename: "r45-diagrams.md",
    title: "R45 Diagrams Note",
    source_kind: "web",
    source_type: "web",
    content_format: "web_markdown",
    source_url: "",
    unit: "section",
    unit_count: 1,
    mime: "text/markdown",
    render_mode: "text",
    has_raw_view: false,
    status: "ready",
    progress: 0,
    cover_url: "",
    error_code: "",
    error_detail: "",
    byte_size: 400,
    size_bytes: 400,
    char_count: 200,
    created_at: 1,
    updated_at: 2,
    last_opened_at: 2,
    collections: [],
    annotation_count: 0,
    outline: [],
    outline_text: "",
    unit_refs: [],
  };

  await context.route("**/api/**", async (route) => {
    const req = route.request();
    const pathname = new URL(req.url()).pathname;
    const json = (payload: unknown) => route.fulfill({ status: 200, json: payload });

    if (!["GET", "HEAD"].includes(req.method())) {
      if (pathname.endsWith("/position")) {
        return json({ locator: 1, progress: 0, updated_at: 2 });
      }
      return json({ ok: true });
    }

    if (pathname === `/api/sessions/${PDF_SESSION_ID}`) {
      return json({
        id: PDF_SESSION_ID,
        session_id: PDF_SESSION_ID,
        title: pdfMaterial.title,
        created_at: 1,
        updated_at: 2,
        status: "idle",
        preferences: { capability: "immersive_reading" },
        active_turns: [],
        messages: [],
      });
    }
    if (pathname === `/api/sessions/${MD_SESSION_ID}`) {
      return json({
        id: MD_SESSION_ID,
        session_id: MD_SESSION_ID,
        title: mdMaterial.title,
        created_at: 1,
        updated_at: 2,
        status: "idle",
        preferences: { capability: "immersive_reading" },
        active_turns: [],
        messages: [],
      });
    }
    if (pathname === `/api/reading/workspaces/${PDF_WORKSPACE_ID}`) {
      return json({
        workspace: {
          workspace_id: PDF_WORKSPACE_ID,
          title: pdfMaterial.title,
          description: "",
          active_material_id: PDF_MATERIAL_ID,
          created_at: 1,
          updated_at: 2,
          tabs: [{ material: pdfMaterial, tab_order: 0, pinned: false, opened: true, added_at: 1 }],
        },
        sessions: [],
      });
    }
    if (pathname === `/api/reading/workspaces/${MD_WORKSPACE_ID}`) {
      return json({
        workspace: {
          workspace_id: MD_WORKSPACE_ID,
          title: mdMaterial.title,
          description: "",
          active_material_id: MD_MATERIAL_ID,
          created_at: 1,
          updated_at: 2,
          tabs: [{ material: mdMaterial, tab_order: 0, pinned: false, opened: true, added_at: 1 }],
        },
        sessions: [],
      });
    }
    if (
      pathname === `/api/reading/workspaces/${PDF_WORKSPACE_ID}/sessions` ||
      pathname === `/api/reading/workspaces/${MD_WORKSPACE_ID}/sessions`
    ) {
      return json({ sessions: [] });
    }
    if (pathname === "/api/reading/supported-formats") {
      return json({
        extensions: [".pdf", ".md"],
        max_bytes: 1024 * 1024,
        raw_view_extensions: [".pdf"],
      });
    }
    if (pathname === "/api/reading/materials") return json([pdfMaterial, mdMaterial]);
    if (pathname === `/api/reading/materials/${PDF_MATERIAL_ID}`) return json(pdfMaterial);
    if (pathname === `/api/reading/materials/${MD_MATERIAL_ID}`) return json(mdMaterial);
    if (pathname === `/api/reading/materials/${PDF_MATERIAL_ID}/render`) {
      return route.fulfill({ contentType: "application/pdf", body: pdfBytes });
    }
    if (pathname === `/api/reading/materials/${PDF_MATERIAL_ID}/units/1`) {
      return json({ locator: 1, unit: "page", text: "Probability Distribution Figure" });
    }
    if (pathname === `/api/reading/materials/${MD_MATERIAL_ID}/assets/fig1.png`) {
      return route.fulfill({ contentType: "image/png", body: IMG_ONE_BYTES });
    }
    if (pathname === `/api/reading/materials/${MD_MATERIAL_ID}/assets/fig2.png`) {
      return route.fulfill({ contentType: "image/png", body: IMG_TWO_BYTES });
    }
    if (pathname === `/api/reading/materials/${MD_MATERIAL_ID}/units/1`) {
      return json({
        locator: 1,
        unit: "section",
        text: `# Visuals\n\n![First Diagram](/api/reading/materials/${MD_MATERIAL_ID}/assets/fig1.png)\n\n![Second Diagram](/api/reading/materials/${MD_MATERIAL_ID}/assets/fig2.png)\n`,
      });
    }
    if (
      pathname.endsWith("/annotations") ||
      pathname.endsWith("/bookmarks") ||
      pathname === "/api/reading/extensions"
    ) {
      return json([]);
    }
    if (pathname.endsWith("/position")) return json({ locator: 1, progress: 0, updated_at: 2 });
    return route.fallback();
  });
}

test.describe("Reading Media & Layout Regressions (F6-5 / R43-R45)", () => {
  for (const target of ["text quote", "declared grid"] as const) {
    test(`Fit text aligns a ${target} citation with its original PDF passage`, async ({ browser, baseURL }) => {
      const context = await browser.newContext({ baseURL, viewport: { width: 1280, height: 900 } });
      await installReadingMediaRoutes(context);
      const page = await context.newPage();
      const reader = `/learning/reading/${PDF_WORKSPACE_ID}/sessions/${PDF_SESSION_ID}`;
      const quote = "Probability Distribution Figure";
      // Each coordinate also fits inside this A4 page in PDF points. Only the
      // declared space distinguishes the 0â€“1000 grid from a PDF-point rect.
      const bbox = [280, 140, 490, 185];
      const params = new URLSearchParams({ unit: "1", material: PDF_MATERIAL_ID });
      if (target === "text quote") params.set("quote", quote);
      else {
        params.set("bbox", bbox.join(","));
        params.set("bboxSpace", "normalised");
      }
      await page.goto(reader);
      await page.getByRole("button", { name: "More", exact: true }).click();
      await page.getByRole("menuitemcheckbox", { name: "Fit text", exact: true }).click();
      await page.goto(`${reader}?${params}`);

      const sheet = page.locator('[data-reader-unit="1"]');
      const flash = sheet.locator("[data-dt-flash-mode]");
      await expect(flash).toBeAttached();
      await expect.poll(() => sheet.evaluate((el, input) => {
        const frame = el.getBoundingClientRect();
        const paper = el.querySelector<HTMLElement>("[data-reader-page-box]")!.getBoundingClientRect();
        const mark = el.querySelector<HTMLElement>("[data-dt-flash-mode]")!.getBoundingClientRect();
        if (paper.width <= frame.width + 20) return Infinity;
        let expected: DOMRect;
        if (input.target === "text quote") {
          const span = Array.from(el.querySelectorAll(".textLayer span")).find(
            (node) => node.textContent === input.quote,
          );
          if (!span) return Infinity;
          const range = document.createRange();
          range.selectNodeContents(span);
          expected = range.getBoundingClientRect();
        } else {
          const [left, top, right, bottom] = input.bbox.map((v) => v / 1000);
          expected = new DOMRect(
            paper.x + left * paper.width, paper.y + top * paper.height,
            (right - left) * paper.width, (bottom - top) * paper.height,
          );
        }
        return Math.max(
          Math.abs(mark.left - expected.left), Math.abs(mark.top - expected.top),
          Math.abs(mark.right - expected.right), Math.abs(mark.bottom - expected.bottom),
        );
      }, { target, quote, bbox })).toBeLessThan(1);
      await context.close();
    });
  }

  test("PDF: lg (1100px) dock resize, Portal picture hotspot zoom, and Fit text ink-margin crop", async ({
    browser, baseURL,
  }) => {
    const context = await browser.newContext({ baseURL, viewport: { width: 1100, height: 800 } });
    await installReadingMediaRoutes(context);
    const page = await context.newPage();
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.goto(`/learning/reading/${PDF_WORKSPACE_ID}/sessions/${PDF_SESSION_ID}`, {
      waitUntil: "networkidle",
    });

    // 1. lg (1100px) docked navigator separator + zero ghost companion separator
    await page.getByRole("button", { name: "Outline · Expand contents" }).click();
    const navSep = page.getByRole("separator", { name: "Resize contents navigator" });
    await expect(navSep).toBeVisible();
    await expect(page.getByRole("separator", { name: "Resize reading companion" })).toHaveCount(0);

    await navSep.focus();
    await page.keyboard.press("End");
    const gridColsAfter = await navSep.evaluate((el) =>
      el.parentElement ? getComputedStyle(el.parentElement).gridTemplateColumns : "",
    );
    const firstColPx = parseFloat(gridColsAfter.split(" ")[0] || "0");
    expect(firstColPx).toBeGreaterThanOrEqual(340);

    // 2. Real pdf.js render: .textLayer passes through whitespace, hotspot opens Portal dialog on body
    const textLayer = page.locator('[data-reader-unit="1"] .textLayer');
    await expect(textLayer).toBeAttached();
    const textLayerPointerEvents = await textLayer.evaluate(
      (el) => getComputedStyle(el).pointerEvents,
    );
    expect(textLayerPointerEvents).toBe("none");

    const hotspot = page.locator('[data-reader-unit="1"] button[aria-label="Zoom image"]').first();
    await expect(hotspot).toBeVisible({ timeout: 15000 });
    await hotspot.click();

    const zoomDialog = page.locator('body > [role="dialog"]').last();
    await expect(zoomDialog).toBeVisible();
    const overlayCanvas = zoomDialog.locator("canvas");
    await expect(overlayCanvas).toBeVisible();
    const canvasSize = await overlayCanvas.evaluate((c) => ({
      w: (c as HTMLCanvasElement).width,
      h: (c as HTMLCanvasElement).height,
    }));
    expect(canvasSize.w).toBeGreaterThan(0);
    expect(canvasSize.h).toBeGreaterThan(0);

    await page.keyboard.press("Escape");
    await expect(zoomDialog).toHaveCount(0);

    // 3. F6-3: Fit text toggles ink-margin auto-crop cleanly and restores on Fit page
    // WP-07 folds Fit text/Fit page into the unified workspace "More" menu when hosted.
    const frameBefore = await page
      .locator('[data-reader-unit="1"]')
      .evaluate((el) => el.getBoundingClientRect().width);
    await page.getByRole("button", { name: "More", exact: true }).click();
    const fitTextItem = page.getByRole("menuitemcheckbox", { name: "Fit text", exact: true });
    await expect(fitTextItem).toBeVisible();
    await expect(fitTextItem).toHaveAttribute("aria-checked", "false");
    await fitTextItem.click();

    const fitPageItem = page.getByRole("menuitemcheckbox", { name: "Fit page", exact: true });
    await expect(fitPageItem).toHaveAttribute("aria-checked", "true");
    await expect
      .poll(async () =>
        page
          .locator('[data-reader-unit="1"] [data-reader-page-box="true"]')
          .evaluate((el) => el.getBoundingClientRect().width),
      )
      .toBeGreaterThan(frameBefore + 20);

    await fitPageItem.click();
    await expect(page.getByRole("menuitemcheckbox", { name: "Fit text", exact: true })).toHaveAttribute(
      "aria-checked",
      "false",
    );
    await page.keyboard.press("Escape");
    await expect
      .poll(async () =>
        page
          .locator('[data-reader-unit="1"] [data-reader-page-box="true"]')
          .evaluate((el) => el.getBoundingClientRect().width),
      )
      .toBeLessThanOrEqual(frameBefore + 2);

    expect(pageErrors).toEqual([]);
    await context.close();
  });

  test("Markdown: ReaderImageLightbox opens via Portal, steps 1/2 -> 2/2, zooms, and closes cleanly", async ({
    browser, baseURL,
  }) => {
    const context = await browser.newContext({ baseURL, viewport: { width: 1440, height: 900 } });
    await installReadingMediaRoutes(context);
    const page = await context.newPage();
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.goto(`/learning/reading/${MD_WORKSPACE_ID}/sessions/${MD_SESSION_ID}`, {
      waitUntil: "networkidle",
    });

    const firstImg = page.locator("article img").first();
    await expect(firstImg).toBeVisible();
    await firstImg.click();

    const lightbox = page.locator('body > [role="dialog"]').last();
    await expect(lightbox).toBeVisible();
    await expect(lightbox).toContainText("1 / 2");

    await lightbox.getByRole("button", { name: "Next image" }).click();
    await expect(lightbox).toContainText("2 / 2");

    await lightbox.getByRole("button", { name: "Zoom in" }).click();
    await expect(lightbox).toContainText("125%");

    const overflowX = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflowX).toBeLessThanOrEqual(0);

    await page.keyboard.press("Escape");
    await expect(lightbox).toHaveCount(0);
    expect(pageErrors).toEqual([]);
    await context.close();
  });
});
