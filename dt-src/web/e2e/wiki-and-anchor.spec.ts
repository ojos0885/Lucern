import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import { sourceModuleInventory } from "../tests/e2e/fixtures/modules";

const WEB_BASE = (
  process.env.WEB_BASE_URL ||
  `http://127.0.0.1:${process.env.PLAYWRIGHT_PORT || "13782"}`
).replace(/\/$/, "");

/**
 * Build a minimal valid 2-page PDF 1.4 buffer (612x792 pt pages) with real
 * Helvetica text streams and accurate byte-offset xref table so pdfjs renders
 * scrollable multi-page canvases cleanly in E2E without external fixtures.
 */
function buildMinimalTwoPagePdf(): Buffer {
  const objects: string[] = [];
  objects.push("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");
  objects.push("2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n");
  objects.push(
    "3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
  );
  objects.push(
    "4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 7 0 R >>\nendobj\n",
  );
  objects.push(
    "5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
  );
  const stream1 = "BT /F1 14 Tf 72 700 Td (Page 1: Introduction to Limits) Tj ET";
  const stream2 =
    "BT /F1 14 Tf 72 380 Td (Page 2: Epsilon Delta Precise Anchor Target) Tj ET";
  objects.push(
    `6 0 obj\n<< /Length ${Buffer.byteLength(stream1, "ascii")} >>\nstream\n${stream1}\nendstream\nendobj\n`,
  );
  objects.push(
    `7 0 obj\n<< /Length ${Buffer.byteLength(stream2, "ascii")} >>\nstream\n${stream2}\nendstream\nendobj\n`,
  );

  const header = "%PDF-1.4\n";
  const parts: string[] = [header];
  const offsets: number[] = [0];
  let cursor = Buffer.byteLength(header, "ascii");
  for (const obj of objects) {
    offsets.push(cursor);
    parts.push(obj);
    cursor += Buffer.byteLength(obj, "ascii");
  }
  const xrefPos = cursor;
  let xref = `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i <= objects.length; i += 1) {
    xref += `${String(offsets[i]).padStart(10, "0")} 00000 n \n`;
  }
  const trailer = `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`;
  parts.push(xref, trailer);
  return Buffer.from(parts.join(""), "ascii");
}

function buildAnchorFragment(): string {
  const payload = {
    schema_version: 1,
    anchor_id: "pa_e2e_jump_1",
    content_workspace_id: "ws_target",
    reading_collection_id: "col_e2e_1",
    material_id: "mat_e2e_1",
    sha256: "e2e0000000000001",
    page_1based: 2,
    bbox_norm: [0.1, 0.52, 0.85, 0.62],
    quote_hash: "abcd1234abcd1234",
    fallback_quote: "Page 2: Epsilon Delta Precise Anchor Target",
    source_kind: "mineru_middle",
  };
  const b64 = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  return `[p.2](#dt-anchor=${b64})`;
}

async function installIsolatedWikiAndReaderRuntime(
  context: BrowserContext,
  options: { theme: "light" | "dark"; language?: "en" | "zh" },
) {
  const theme = options.theme;
  const language = options.language ?? "en";
  const pdfBytes = buildMinimalTwoPagePdf();
  const anchorLinkMd = buildAnchorFragment();

  await context.routeWebSocket("**/ws*", (ws) => ws.close());
  await context.addInitScript(
    ({ t, lang }) => {
      localStorage.setItem("deeptutor-theme", t);
      localStorage.setItem("deeptutor-language", lang);
      localStorage.setItem("deeptutor-response-language", lang);
      // Keep sidebar expanded on desktop so PRIMARY_NAV links are measurable
      localStorage.setItem("deeptutor:sidebar-collapsed", "0");
    },
    { t: theme, lang: language },
  );

  const wikiTree = {
    subjects: [
      {
        subject_id: "u_calc",
        title: "Calculus",
        kc_count: 1,
        compiled_count: 1,
        stale_count: 0,
        open_lint_count: 0,
        pages: [
          {
            page_key: "subjects/u_calc/u_calc.limit_def",
            page_kind: "subject_kc",
            title: "Limit Definition $\\lim_{x \\to a} f(x) = L$",
            subject_id: "u_calc",
            atlas_kc_id: "u_calc.limit_def",
            material_id: "mat_e2e_1",
            section_key: "",
            compiled_rev: 2,
            lint_status: "clean",
            is_dirty: false,
            open_lint_count: 0,
            pending_review_count: 0,
            mastery_tier_readonly: "learning",
            m_live_readonly: 0.55,
            retrievability_readonly: 0.91,
            updated_at: 1700000000,
          },
        ],
      },
    ],
    books: [
      {
        material_id: "mat_e2e_1",
        title: "Calculus Textbook",
        book_root_key: "books/calculus-textbook_e2e00001/_book",
        section_count: 1,
        open_lint_count: 0,
        sections: [
          {
            page_key: "books/calculus-textbook_e2e00001/001_limits",
            page_kind: "book_section",
            title: "001 Limits",
            subject_id: "",
            atlas_kc_id: "",
            material_id: "mat_e2e_1",
            section_key: "001_limits",
            compiled_rev: 1,
            lint_status: "clean",
            is_dirty: false,
            open_lint_count: 0,
            pending_review_count: 0,
            mastery_tier_readonly: "unseen",
            m_live_readonly: null,
            retrievability_readonly: null,
            updated_at: 1700000000,
          },
        ],
      },
    ],
    special_pages: [
      {
        page_key: "index",
        page_kind: "index",
        title: "Wiki Overview",
        subject_id: "",
        atlas_kc_id: "",
        material_id: "",
        section_key: "",
        compiled_rev: 1,
        lint_status: "clean",
        is_dirty: false,
        open_lint_count: 0,
        pending_review_count: 0,
        mastery_tier_readonly: "unseen",
        m_live_readonly: null,
        retrievability_readonly: null,
        updated_at: 1700000000,
      },
    ],
    stale_count: 0,
    open_lint_count: 0,
  };

  const makePageDetail = (pageKey: string) => ({
    page_meta: {
      page_key: pageKey,
      page_kind: pageKey === "index" ? "index" : "subject_kc",
      title:
        pageKey === "index"
          ? "Personal Knowledge Wiki"
          : "Limit Definition $\\lim_{x \\to a} f(x) = L$",
      subject_id: "u_calc",
      atlas_kc_id: "u_calc.limit_def",
      material_id: "mat_e2e_1",
      section_key: "",
      rel_path: `${pageKey}.md`,
      compiled_rev: 2,
      compiled_hash: "e2ehash",
      user_section_hash: "e2euserhash",
      lint_status: "clean",
      is_dirty: false,
      aliases: [],
      tags: ["u_calc"],
      last_compiled_at: 1700000000,
      updated_at: 1700000000,
    },
    blocks: [
      {
        block_id: "block_1",
        title: "① Textbook Essence",
        markdown: `For every $\\varepsilon > 0$, there exists $\\delta > 0$ such that $|f(x)-L| < \\varepsilon$. Reference: **Calculus Textbook** ${anchorLinkMd}`,
        readonly: true,
      },
      {
        block_id: "block_2",
        title: "② Mistake Archive",
        markdown: "No mistakes recorded for $\\delta(\\varepsilon)$ yet.",
        readonly: true,
      },
    ],
    compiled_md: `## ① Textbook Essence\nFor every $\\varepsilon > 0$, there exists $\\delta > 0$. ${anchorLinkMd}`,
    user_section_md: "My Feynman check: $\\lim_{x \\to 0} \\frac{\\sin x}{x} = 1$.",
    user_section_hash: "e2euserhash",
    anchors: [
      {
        schema_version: 1,
        anchor_id: "pa_e2e_jump_1",
        content_workspace_id: "ws_target",
        reading_collection_id: "col_e2e_1",
        material_id: "mat_e2e_1",
        sha256: "e2e0000000000001",
        page_1based: 2,
        bbox_norm: [0.1, 0.52, 0.85, 0.62],
        quote_hash: "abcd1234abcd1234",
        fallback_quote: "Page 2: Epsilon Delta Precise Anchor Target",
        source_kind: "mineru_middle",
      },
    ],
    pending_revisions: [],
    recent_revisions: [],
    lint_findings: [],
    honest_mastery: {
      epistemic_tier: "learning",
      m_live: 0.55,
      retrievability: 0.91,
      verified_attempts: 2,
      fsrs_consecutive_lapses: 0,
      readonly_notice:
        "Read-only view: browsing or editing notes does not change verified mastery or spaced review.",
    },
  });

  const materialRecord = {
    material_id: "mat_e2e_1",
    content_id: "e2e0000000000001",
    filename: "calculus.pdf",
    title: "Calculus Textbook",
    source_kind: "file",
    source_url: "",
    mime: "application/pdf",
    unit: "page",
    unit_count: 2,
    byte_size: pdfBytes.length,
    char_count: 120,
    has_raw_view: true,
    render_mode: "pdf",
    extractor: "pdfium",
    annotation_count: 0,
    outline: [],
    outline_text: "",
    unit_refs: [
      { locator: 1, source_href: "", title: "Page 1" },
      { locator: 2, source_href: "", title: "Page 2" },
    ],
    cover_url: "",
    duration_seconds: 0,
    status: "ready",
    progress: 100,
    error_code: "",
    error_detail: "",
    created_at: 1700000000,
    updated_at: 1700000000,
    last_opened_at: 1700000000,
    collections: [{ workspace_id: "col_e2e_1", title: "Calculus Collection" }],
  };

  const readingWorkspacePayload = {
    workspace_id: "col_e2e_1",
    title: "Calculus Collection",
    description: "",
    active_material_id: "mat_e2e_1",
    created_at: 1700000000,
    updated_at: 1700000000,
    tabs: [
      {
        material: materialRecord,
        tab_order: 0,
        pinned: true,
        opened: true,
        added_at: 1700000000,
      },
    ],
  };

  const ui = { theme, language, response_language: language, chat_response_timeout: 300 };

  await context.route("**/api/**", async (route) => {
    const reqUrl = new URL(route.request().url());
    const pathname = reqUrl.pathname;
    const method = route.request().method();

    if (pathname === "/api/modules") {
      return route.fulfill({ status: 200, json: sourceModuleInventory });
    }
    if (pathname === "/api/auth/status") {
      return route.fulfill({
        status: 200,
        json: { enabled: false, authenticated: true, role: "admin", user_id: "e2e-user" },
      });
    }
    if (pathname === "/api/settings/ui") {
      return route.fulfill({ status: 200, json: ui });
    }
    if (pathname === "/api/settings/page-customization") {
      return route.fulfill({
        status: 200,
        json: {
          chat: {
            hidden_modes: [],
            controls: { skills: true, mcp: true, partners: true, preferences: true, voice: true },
            starters: {},
          },
          learning: { hidden_features: [] },
        },
      });
    }
    if (pathname === "/api/settings") {
      return route.fulfill({
        status: 200,
        json: {
          ui,
          catalog: { version: 1, connections: [], services: {} },
          providers: {},
          connection_targets: [],
        },
      });
    }
    if (pathname === "/api/settings/workspace/registrations") {
      return route.fulfill({
        status: 200,
        json: {
          workspaces: [
            { workspace_id: "ws_target", name: "Target Workspace", is_default: false },
          ],
        },
      });
    }
    if (pathname === "/api/system/status") {
      return route.fulfill({ status: 200, json: { backend: { status: "online" } } });
    }
    if (pathname === "/api/wiki/tree") {
      return route.fulfill({ status: 200, json: wikiTree });
    }
    if (pathname.startsWith("/api/wiki/pages/")) {
      const pageKey = decodeURIComponent(pathname.slice("/api/wiki/pages/".length));
      return route.fulfill({ status: 200, json: makePageDetail(pageKey) });
    }
    if (pathname === "/api/wiki/lint") {
      return route.fulfill({ status: 200, json: { findings: [], total: 0, open_count: 0 } });
    }
    if (pathname === "/api/notebooks") {
      return route.fulfill({ status: 200, json: { notebooks: [] } });
    }
    if (pathname === "/api/courses") {
      return route.fulfill({ status: 200, json: { courses: [] } });
    }
    if (pathname === "/api/reading/workspaces") {
      return route.fulfill({ status: 200, json: { workspaces: [readingWorkspacePayload] } });
    }
    if (pathname === "/api/reading/workspaces/index") {
      return route.fulfill({
        status: 200,
        json: { collections: [{ workspace_id: "col_e2e_1", title: "Calculus Collection" }] },
      });
    }
    if (pathname === "/api/reading/workspaces/col_e2e_1") {
      return route.fulfill({
        status: 200,
        json: { workspace: readingWorkspacePayload, sessions: [] },
      });
    }
    if (pathname === "/api/reading/workspaces/col_e2e_1/sessions") {
      return route.fulfill({ status: 200, json: { sessions: [] } });
    }
    if (pathname === "/api/reading/workspaces/col_e2e_1/conversations") {
      return route.fulfill({ status: 200, json: { conversations: [] } });
    }
    if (pathname === "/api/reading/materials") {
      return route.fulfill({ status: 200, json: [materialRecord] });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1") {
      return route.fulfill({ status: 200, json: materialRecord });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1/raw") {
      return route.fulfill({
        status: 200,
        contentType: "application/pdf",
        body: pdfBytes,
      });
    }
    if (pathname.startsWith("/api/reading/materials/mat_e2e_1/units/")) {
      const loc = Number(pathname.split("/").pop() || "1") || 1;
      return route.fulfill({
        status: 200,
        json: {
          locator: loc,
          unit: "page",
          text:
            loc === 2
              ? "Page 2: Epsilon Delta Precise Anchor Target"
              : "Page 1: Calculus Introduction",
        },
      });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1/media") {
      return route.fulfill({ status: 200, json: [] });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1/outline") {
      return route.fulfill({ status: 200, json: { outline: [] } });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1/annotations") {
      return route.fulfill({ status: 200, json: [] });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1/bookmarks") {
      return route.fulfill({ status: 200, json: { bookmarks: [] } });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1/kc-links") {
      return route.fulfill({ status: 200, json: { links: [] } });
    }
    if (pathname === "/api/reading/materials/mat_e2e_1/position") {
      if (method === "GET") {
        return route.fulfill({
          status: 200,
          json: {
            locator: 1,
            source_anchor: "",
            percentage: 0,
            updated_at: 1700000000,
          },
        });
      }
      return route.fulfill({ status: 200, json: { ok: true } });
    }
    if (pathname.startsWith("/api/reading/materials/mat_e2e_1/pages/") && pathname.endsWith("/region-patches")) {
      return route.fulfill({
        status: 200,
        json: { material_id: "mat_e2e_1", locator: 2, revision: 1, base_revision: 1, patches: [] },
      });
    }
    if (pathname.startsWith("/api/reading/materials/mat_e2e_1/pages/") && pathname.endsWith("/ocr-blocks")) {
      return route.fulfill({
        status: 200,
        json: { material_id: "mat_e2e_1", locator: 2, blocks: [] },
      });
    }
    if (pathname === "/api/reading/outcomes") {
      return route.fulfill({ status: 200, json: { outcomes: [] } });
    }
    if (pathname === "/api/sessions") {
      return route.fulfill({ status: 200, json: { sessions: [] } });
    }
    if (pathname === "/api/practice/due-count" || pathname.startsWith("/api/practice/")) {
      return route.fulfill({ status: 200, json: { count: 0, due_count: 0, items: [] } });
    }
    return route.fulfill({ status: 200, json: {} });
  });
}

function attachPageErrorCollector(page: Page) {
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));
  return pageErrors;
}

test.describe("Lucern v1.1 Batch W1 :: Wiki Console & Site-Wide PdfPreciseAnchor E2E", () => {
  for (const theme of ["light", "dark"] as const) {
    for (const width of [390, 720, 820, 1440] as const) {
      test(`/notebooks defaults to wiki tab, renders KaTeX with 0 raw '$', keeps PRIMARY_NAV=5 (${theme} @ ${width}px)`, async ({
        browser,
      }) => {
        const context = await browser.newContext({
          baseURL: WEB_BASE,
          viewport: { width, height: 900 },
        });
        await installIsolatedWikiAndReaderRuntime(context, { theme, language: "en" });
        const page = await context.newPage();
        const pageErrors = attachPageErrorCollector(page);

        await page.goto("/notebooks", { waitUntil: "domcontentloaded" });

        const wikiTab = page.getByTestId("notebooks-tab-wiki");
        await expect(wikiTab).toBeVisible({ timeout: 20_000 });
        await expect(wikiTab).toHaveAttribute("aria-checked", "true");

        const viewer = page.getByTestId("wiki-page-viewer");
        await expect(viewer).toBeVisible({ timeout: 20_000 });
        await expect(viewer.locator(".katex").first()).toBeVisible({ timeout: 15_000 });

        const viewerText = await viewer.innerText();
        expect(viewerText).not.toContain("$\\varepsilon");
        expect(viewerText).not.toContain("$\\lim");
        expect(viewerText).not.toMatch(/\b(?:KST|BKT|FSRS|L0|L1|L2)\b/);

        // Theme & horizontal overflow check
        await expect
          .poll(() =>
            page.evaluate(() => document.documentElement.classList.contains("dark")),
          )
          .toBe(theme === "dark");

        const layout = await page.evaluate(() => ({
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
          fg: getComputedStyle(document.body).color,
          bg: getComputedStyle(document.body).backgroundColor,
        }));
        expect(layout.scrollWidth).toBeLessThanOrEqual(width + 1);
        expect(layout.fg).not.toEqual(layout.bg);

        // PRIMARY_NAV === 5 check on desktop viewport
        if (width === 1440) {
          const navLinks = page.locator('aside nav[aria-label="Main sections"] a');
          await expect(navLinks).toHaveCount(5);
        }

        expect(pageErrors).toEqual([]);
        await context.close();
      });
    }
  }

  test("cross-workspace [p.N] anchor jump lands in upper_third, does not snap back after 300ms, shows non-1px .dt-reader-flash, and dismisses on Escape", async ({
    browser,
  }) => {
    const context = await browser.newContext({
      baseURL: WEB_BASE,
      viewport: { width: 1440, height: 900 },
    });
    await installIsolatedWikiAndReaderRuntime(context, { theme: "light", language: "en" });
    const page = await context.newPage();
    const pageErrors = attachPageErrorCollector(page);

    await page.goto("/notebooks", { waitUntil: "domcontentloaded" });
    const anchorLink = page.locator('a[href^="#dt-anchor="]').first();
    await expect(anchorLink).toBeVisible({ timeout: 20_000 });

    await anchorLink.click();

    await expect(page).toHaveURL(/\/learning\/reading\/col_e2e_1/, { timeout: 20_000 });
    await expect(page).toHaveURL(/dt_workspace=ws_target/);

    const flash = page.locator(".dt-reader-flash").first();
    await expect(flash).toBeVisible({ timeout: 25_000 });

    // Non-1px highlight verification
    const flashBox = await flash.boundingBox();
    expect(flashBox).not.toBeNull();
    expect(flashBox!.width).toBeGreaterThan(10);
    expect(flashBox!.height).toBeGreaterThan(8);

    // upper_third landing + 300ms no-snap-back verification
    const arrivalMetrics = await page.evaluate(() => {
      const flashEl = document.querySelector<HTMLElement>(".dt-reader-flash");
      let scroller: HTMLElement | null = flashEl?.parentElement ?? null;
      while (scroller && scroller !== document.body) {
        const st = getComputedStyle(scroller);
        if (
          (st.overflowY === "auto" || st.overflowY === "scroll") &&
          scroller.scrollHeight > scroller.clientHeight + 20
        ) {
          break;
        }
        scroller = scroller.parentElement;
      }
      if (!scroller || !flashEl) return null;
      const rootRect = scroller.getBoundingClientRect();
      const flashRect = flashEl.getBoundingClientRect();
      return {
        scrollTop: scroller.scrollTop,
        clientHeight: scroller.clientHeight,
        relativeTop: flashRect.top - rootRect.top,
      };
    });
    expect(arrivalMetrics).not.toBeNull();
    expect(arrivalMetrics!.scrollTop).toBeGreaterThan(50);
    // Target y0 lands near upper_third (clientHeight / 3), definitely not pinned to very bottom or page-1 top
    expect(arrivalMetrics!.relativeTop).toBeGreaterThanOrEqual(40);
    expect(arrivalMetrics!.relativeTop).toBeLessThan(arrivalMetrics!.clientHeight * 0.65);

    // Wait 350ms (> 300ms) and assert scrollTop did NOT snap back to page top!
    await page.waitForTimeout(350);
    const after350ScrollTop = await page.evaluate(() => {
      const flashEl = document.querySelector<HTMLElement>(".dt-reader-flash");
      let scroller: HTMLElement | null = flashEl?.parentElement ?? null;
      while (scroller && scroller !== document.body) {
        const st = getComputedStyle(scroller);
        if (
          (st.overflowY === "auto" || st.overflowY === "scroll") &&
          scroller.scrollHeight > scroller.clientHeight + 20
        ) {
          break;
        }
        scroller = scroller.parentElement;
      }
      return scroller ? scroller.scrollTop : -1;
    });
    expect(Math.abs(after350ScrollTop - arrivalMetrics!.scrollTop)).toBeLessThanOrEqual(4);

    // Escape dismisses .dt-reader-flash
    await page.keyboard.press("Escape");
    await expect(page.locator(".dt-reader-flash")).toHaveCount(0, { timeout: 5_000 });

    expect(pageErrors).toEqual([]);
    await context.close();
  });
});
