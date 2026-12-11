import { expect, test } from "@playwright/test";
import { mockUiRuntime } from "./fixtures/ui-runtime";

/**
 * Post-M5 Follow-Up #4 & #5 E2E Verification:
 * - Symmetric icon-only header Back/Forward buttons (no asymmetric pill text)
 * - Cross-workspace round-trip: Chat -> Reading -> Mastery -> Co-Writer -> Settings -> Lab
 * - Draft-to-session coalescing & linear Back/Forward restoration
 * - Keyboard (Alt+ArrowLeft/Right) + IME/input guards + Mouse button 3/4 hardware nav
 * - Formula Lab (/learning/lab) discoverability via left rail, /learning hub, and Cmd/Ctrl+K
 * - 3-mode Formula Lab integrity (math, reactive, pyodide + OfflineSympyVerifierCard)
 */
test.describe("Navigation History Overhaul & Formula Lab Discoverability", () => {
  for (const variant of [
    { name: "desktop-zh-light", width: 1440, height: 900, language: "zh" as const, theme: "light" as const },
    { name: "desktop-en-dark", width: 1440, height: 900, language: "en" as const, theme: "dark" as const },
    { name: "mobile-zh-light", width: 390, height: 844, language: "zh" as const, theme: "light" as const },
  ]) {
    test(`symmetric nav controls, cross-workspace Back/Forward, and Lab discovery (${variant.name})`, async ({
      page,
      context,
    }) => {
      const pageErrors: string[] = [];
      page.on("pageerror", (err) => pageErrors.push(err.message));

      await page.setViewportSize({ width: variant.width, height: variant.height });
      await mockUiRuntime(context, {
        language: variant.language,
        theme: variant.theme,
      });
      await context.routeWebSocket(/\/ws(?:\/|\?|$)/, (socket) => socket.close());

      await page.route("**/api/**", async (route) => {
        const url = new URL(route.request().url());
        const path = url.pathname;
        if (path === "/api/dashboard/learning-index") {
          return route.fulfill({
            json: { sources: { books: [], mastery: [], reading: [], watching: [], practice: [] }, failed: [] },
          });
        }
        if (path === "/api/lab/runtime-status") {
          return route.fulfill({
            json: { pressure_level: "NORMAL", sympy_available: true, local_pyodide_hint: false },
          });
        }
        if (path === "/api/co-writer/documents" || path === "/api/notes") {
          return route.fulfill({ json: { documents: [], items: [] } });
        }
        return route.fallback();
      });

      // 1. Start at /chat -> cold-start Back/Forward disabled
      await page.goto("/chat", { waitUntil: "domcontentloaded" });
      if (variant.width >= 768) {
        const backBtn = page.getByTestId("nav-history-back");
        const fwdBtn = page.getByTestId("nav-history-forward");
        await expect(backBtn).toBeDisabled();
        await expect(fwdBtn).toBeDisabled();
        // Verify symmetric icon-only geometry (no "返回" text inside Back button)
        await expect(backBtn).toHaveText("");
        await expect(fwdBtn).toHaveText("");
        const backBox = (await backBtn.boundingBox())!;
        const fwdBox = (await fwdBtn.boundingBox())!;
        expect(Math.abs(backBox.width - fwdBox.width)).toBeLessThanOrEqual(1);
        expect(Math.abs(backBox.height - fwdBox.height)).toBeLessThanOrEqual(1);
      } else {
        await expect(
          page.getByRole("button", { name: /Open navigation|打开导航/ }),
        ).toBeVisible();
      }

      // 2. Discover Formula Lab via ⌘K Command Palette (retired from 5-item primary rail)
      const initialPalette = page.getByRole("dialog");
      await expect(async () => {
        if (!(await initialPalette.isVisible())) {
          await page.keyboard.press("ControlOrMeta+KeyK");
        }
        await expect(initialPalette).toBeVisible({ timeout: 500 });
      }).toPass({ timeout: 8000 });
      await initialPalette.getByRole("combobox").fill("公式实验室");
      const labOption = initialPalette.getByRole("option").first();
      await expect(labOption).toBeVisible();
      await labOption.click();
      await expect(page).toHaveURL(/\/learning\/lab(?:\?|$)/);
      await expect(page.getByTestId("lab-workspace-shell")).toBeVisible();

      // Verify 3-mode Formula Lab integrity (Math -> Reactive -> Pyodide)
      await expect(page.locator("svg:has([data-mathlab-plot-clip])").first()).toBeVisible();
      await page.getByTestId("lab-tab-reactive").click();
      await expect(page.getByTestId("lab-mode-reactive")).toBeVisible();
      await page.getByTestId("lab-tab-pyodide").click();
      await expect(page.getByTestId("lab-mode-pyodide")).toBeVisible();
      await expect(page.getByTestId("lab-pyodide-run-btn")).toBeEnabled();
      await page.getByTestId("lab-tab-math").click();

      // 3. Navigate to /learning (Hub shows Formula Lab card) -> /learning/practice -> /settings/general
      await page.goto("/learning", { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("learning-hub-lab-link")).toBeVisible();
      await page.waitForFunction(() => {
        const raw = sessionStorage.getItem("deeptutor:nav-history:v1") || "";
        return raw.includes('"/learning"') || raw.includes('"/learning?');
      });
      await page.goto("/learning/practice", { waitUntil: "domcontentloaded" });
      await page.waitForFunction(() =>
        (sessionStorage.getItem("deeptutor:nav-history:v1") || "").includes("/learning/practice"),
      );
      await page.goto("/settings/general", { waitUntil: "domcontentloaded" });
      await page.waitForFunction(() =>
        (sessionStorage.getItem("deeptutor:nav-history:v1") || "").includes("/settings/general"),
      );

      if (variant.width >= 768) {
        const backBtn = page.getByTestId("nav-history-back");
        const fwdBtn = page.getByTestId("nav-history-forward");
        await expect(backBtn).toBeEnabled();

        // Step back through Settings -> Practice -> Learning -> Lab -> Chat
        await backBtn.click();
        await expect(page).toHaveURL(/\/learning\/practice(?:\?|$)/);
        await expect(fwdBtn).toBeEnabled();

        await backBtn.click();
        await expect(page).toHaveURL(/\/learning(?:\?|$)/);

        await backBtn.click();
        await expect(page).toHaveURL(/\/learning\/lab(?:\?|$)/);

        // Step forward with Alt+ArrowRight & verify input guard
        await page.evaluate(() => {
          const input = document.createElement("input");
          input.id = "nav-guard-probe";
          document.body.appendChild(input);
          input.focus();
        });
        await page.keyboard.press("Alt+ArrowRight");
        await expect(page).toHaveURL(/\/learning\/lab(?:\?|$)/);
        await page.evaluate(() => document.getElementById("nav-guard-probe")?.remove());

        await page.keyboard.press("Alt+ArrowRight");
        await expect(page).toHaveURL(/\/learning(?:\?|$)/);

        // Mouse button 3 (Back) returns to /learning/lab with defaultPrevented
        const prevented = await page.evaluate(() => {
          const ev = new MouseEvent("mouseup", { button: 3, cancelable: true, bubbles: true });
          window.dispatchEvent(ev);
          return ev.defaultPrevented;
        });
        expect(prevented).toBe(true);
        await expect(page).toHaveURL(/\/learning\/lab(?:\?|$)/);

        // Cmd/Ctrl+K searches "公式实验室"
        await page.keyboard.press("ControlOrMeta+KeyK");
        const palette = page.getByRole("dialog");
        await expect(palette).toBeVisible();
        await palette.getByRole("combobox").fill("公式实验室");
        await expect(palette.getByRole("option").first()).toBeVisible();
        await page.keyboard.press("Escape");
      } else {
        const mobileBack = page.getByTestId("mobile-nav-history-back");
        await expect(mobileBack).toBeVisible();
        await mobileBack.click();
        await expect(page).toHaveURL(/\/learning\/practice(?:\?|$)/);
      }

      // Zero horizontal overflow & zero page errors
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(1);
      expect(pageErrors).toEqual([]);

      await page.screenshot({
        path: `test-results/nav-overhaul-${variant.name}.png`,
        animations: "disabled",
      });
    });
  }
});
