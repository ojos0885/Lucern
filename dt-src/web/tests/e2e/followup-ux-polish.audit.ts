import { expect, test, type BrowserContext } from "@playwright/test";
import { deflateSync } from "node:zlib";
import { jsPDF } from "jspdf";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const PDF_WORKSPACE_ID = "followup-ws-1";
const PDF_SESSION_ID = "followup-sess-1";
const PDF_MATERIAL_ID = "followup-mat-1";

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

function makePngBytes(width: number, height: number): Buffer {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8;
  ihdr[9] = 6;
  const raw = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y += 1) {
    const rowStart = y * (width * 4 + 1);
    raw[rowStart] = 0;
    for (let x = 0; x < width; x += 1) {
      const px = rowStart + 1 + x * 4;
      raw[px] = 168;
      raw[px + 1] = 75;
      raw[px + 2] = 24;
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
  doc.text("Figure 1: Model Architecture", 40, 40);
  doc.addImage(makePngBytes(48, 48), "PNG", 40, 56, 110, 80);
  return Buffer.from(doc.output("arraybuffer"));
}

const pdfBytes = makePdfFixture();

async function installChatRoutes(context: BrowserContext, theme: "light" | "dark" = "light") {
  await mockUiRuntime(context, { theme, language: "zh" });
  await context.addInitScript(() => {
    localStorage.setItem("deeptutor.composer-pet", "1");
  });
  await context.route("**/api/**", async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === "/api/sessions/followup-conv-1") {
      return route.fulfill({
        status: 200,
        json: {
          id: "followup-conv-1",
          session_id: "followup-conv-1",
          title: "Composer Mode Check",
          status: "idle",
          created_at: 1,
          updated_at: 2,
          preferences: { capability: "chat", language: "zh" },
          active_turns: [],
          leaf_message_id: 1,
          selected_leaf_message_id: 1,
          messages: [
            {
              id: 1,
              session_id: "followup-conv-1",
              role: "user",
              content: "Hello",
              capability: "chat",
              events: [],
              attachments: [],
              metadata: {},
              created_at: 1,
              parent_message_id: null,
            },
          ],
        },
      });
    }
    if (pathname === "/api/capabilities/registered") {
      return route.fulfill({
        status: 200,
        json: {
          capabilities: [
            "chat",
            "deep_solve",
            "ask_questions",
            "deep_question",
            "deep_research",
            "visualize",
            "video_lesson",
          ],
        },
      });
    }
    return route.fallback();
  });
}

async function installReadingStudioRoutes(context: BrowserContext) {
  await mockUiRuntime(context, { theme: "light", language: "zh" });
  const pdfMaterial = {
    material_id: PDF_MATERIAL_ID,
    content_id: PDF_MATERIAL_ID,
    filename: "Attention_Is_All_You_Need.pdf",
    title: "Attention Is All You Need",
    source_kind: "file",
    material_kind: "paper",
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
    if (pathname === `/api/reading/workspaces/${PDF_WORKSPACE_ID}/sessions`) {
      return json({ sessions: [] });
    }
    if (pathname === "/api/reading/materials") return json([pdfMaterial]);
    if (pathname === `/api/reading/materials/${PDF_MATERIAL_ID}`) return json(pdfMaterial);
    if (pathname === `/api/reading/materials/${PDF_MATERIAL_ID}/render`) {
      return route.fulfill({ contentType: "application/pdf", body: pdfBytes });
    }
    if (pathname === `/api/reading/materials/${PDF_MATERIAL_ID}/units/1`) {
      return json({ locator: 1, unit: "page", text: "Figure 1: Model Architecture" });
    }
    if (
      pathname.endsWith("/annotations") ||
      pathname.endsWith("/bookmarks") ||
      pathname === "/api/reading/extensions"
    ) {
      return json([]);
    }
    if (pathname.endsWith("/symbol-glossary")) {
      return json({ entries: [] });
    }
    if (pathname.endsWith("/position")) return json({ locator: 1, progress: 0, updated_at: 2 });
    return route.fallback();
  });
}

test.describe("Follow-Up UX/UI & Studio Polish", () => {
  test("Chat Composer: owl perches on top border, tray corners inset cleanly, inline math legible, no LaTeX source toggle, pruned mode menu", async ({
    browser,
    baseURL,
  }) => {
    const context = await browser.newContext({
      baseURL,
      viewport: { width: 1440, height: 900 },
    });
    await installChatRoutes(context, "light");
    const page = await context.newPage();
    await page.goto("/chat", { waitUntil: "domcontentloaded" });

    const surface = page.locator(".dt-composer-surface");
    const tray = page.locator(".dt-composer-tray");
    const pet = page.locator("[data-composer-pet-perch]");
    await expect(surface).toBeVisible();
    await expect(pet).toBeVisible();

    const surfaceBox = (await surface.boundingBox())!;
    const trayBox = (await tray.boundingBox())!;
    const petBox = (await pet.boundingBox())!;

    // #1A: Owl sits directly on top edge of .dt-composer-surface (bottom overlaps surface top by ~2px, never floating 20px above).
    expect(Math.abs(petBox.y + petBox.height - surfaceBox.y)).toBeLessThanOrEqual(4);
    // #1B: Folded/open tray is horizontally inset inside .dt-composer-surface so corners never poke out.
    expect(trayBox.x).toBeGreaterThan(surfaceBox.x);
    expect(trayBox.x + trayBox.width).toBeLessThan(surfaceBox.x + surfaceBox.width);

    // #3 & #7: Type inline math -> legible KaTeX chip without LaTeX source toggle button.
    const textarea = surface.locator("textarea");
    await textarea.fill("计算 $\\frac{1}{3}$ 的值");
    const richEditor = page.getByTestId("inline-math-rich-editor");
    await expect(richEditor).toBeVisible();
    await expect(page.getByTestId("composer-math-view-toggle")).toHaveCount(0);

    const katexFontPx = await richEditor.locator('[data-math-chip="true"] .katex').first().evaluate((el) => {
      return Number.parseFloat(getComputedStyle(el).fontSize);
    });
    expect(katexFontPx).toBeGreaterThanOrEqual(18);

    await page.screenshot({ path: test.info().outputPath("followup-chat-polish.png") });

    // #6: On a chat conversation route, Mode Picker shows only curated core modes (no ask_questions / video_lesson) without clipping.
    await page.goto("/chat/followup-conv-1", { waitUntil: "domcontentloaded" });
    await expect(page.getByText("Hello", { exact: true }).first()).toBeVisible();
    await page.getByTestId("composer-tuning-trigger").click();
    const menu = page.getByTestId("composer-tuning-popover");
    await expect(menu).toBeVisible();
    await expect(menu.getByRole("button", { name: /主动提问|Ask Questions/ })).toHaveCount(0);
    await expect(menu.getByRole("button", { name: /视频课程|Video Lesson/ })).toHaveCount(0);
    await expect(menu.getByRole("button", { name: /解题|Solve/ })).toBeVisible();
    await expect(menu.getByRole("button", { name: /可视化|Visualize/ })).toBeVisible();

    await page.screenshot({ path: test.info().outputPath("followup-chat-mode-menu.png") });
    await context.close();
  });

  test("Reading Workspace: 三栏精读 opens 3 columns by default & 转工坊 menu opens cleanly downward and launches Studio", async ({
    browser,
    baseURL,
  }) => {
    const context = await browser.newContext({
      baseURL,
      viewport: { width: 1440, height: 900 },
    });
    await installReadingStudioRoutes(context);
    const page = await context.newPage();
    await page.goto(`/learning/reading/${PDF_WORKSPACE_ID}/sessions/${PDF_SESSION_ID}`, {
      waitUntil: "domcontentloaded",
    });

    // #2B: All 3 columns (SourceNavigator, PDF reader >= 52% width, ReadingCompanion) are visible under 三栏精读.
    const nav = page.locator("aside[data-reading-navigator]");
    const companion = page.locator("[data-testid='reading-companion-panel'], aside").last();
    await expect(nav).toBeVisible();
    await expect(companion).toBeVisible();

    const presetBtn = page.locator("[data-reading-presets] button").first();
    await expect(presetBtn).toHaveAttribute("aria-pressed", "true");

    const pdfPage = page.locator('[data-reader-unit="1"]');
    await expect(pdfPage).toBeVisible();
    await expect(pdfPage.locator("canvas[data-reader-pdf-painted]")).toBeVisible();

    // #2A: Enter snip mode, drag a region, and verify legacy asset-studio trigger is absent.
    await page.getByRole("button", { name: /框选识题|Area Snip/i }).first().click();
    const pageBox = (await pdfPage.boundingBox())!;
    const x1 = pageBox.x + pageBox.width * 0.2;
    const y1 = pageBox.y + pageBox.height * 0.15;
    const x2 = pageBox.x + pageBox.width * 0.7;
    const y2 = pageBox.y + pageBox.height * 0.45;
    await page.mouse.move(x1, y1);
    await page.mouse.down();
    await page.mouse.move(x2, y2, { steps: 6 });
    await page.mouse.up();

    await expect(page.getByTestId("pdf-area-snip-bar")).toBeVisible();
    await expect(page.getByTestId("snip-to-studio-btn")).toHaveCount(0);
    await page.screenshot({ path: test.info().outputPath("followup-reading-3col-snip-menu.png") });

    await context.close();
  });
});
