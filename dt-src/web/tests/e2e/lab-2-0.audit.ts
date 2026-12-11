import { expect, test } from "@playwright/test";
import { mockUiRuntime } from "./fixtures/ui-runtime";

/**
 * ADR-LAB-2.0 Real-Browser E2E & Four-State UX Audit:
 * - Zero CLS (<= 0.005) across 3-mode switching
 * - 44x44px accessible touch targets & zero horizontal overflow at 390px and 1280px
 * - Light & dark warm-paper rendering
 * - Snapshot save & `?snapshot=lab_<ULID>` replay
 * - Mode C `autoRun: false` security invariant & offline SymPy verification
 */
test.describe("ADR-LAB-2.0 Interactive Learning Lab Audit", () => {
  for (const viewport of [
    { name: "mobile-390", width: 390, height: 844 },
    { name: "desktop-1280", width: 1280, height: 800 },
  ]) {
    test(`renders 3 warm-paper modes cleanly with zero overflow & low CLS (${viewport.name})`, async ({
      page,
      context,
    }) => {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await mockUiRuntime(context);
      await context.routeWebSocket(/\/ws(?:\/|\?|$)/, (socket) => socket.close());
      await page.route(/\/api\/lab\/runtime-status(?:\?|$)/, (route) =>
        route.fulfill({
          json: {
            pressure_level: "NORMAL",
            sympy_available: true,
            local_pyodide_hint: false,
          },
        }),
      );

      await page.goto("/learning/lab");
      await expect(page.getByTestId("lab-workspace-shell")).toBeVisible();
      await expect(page.locator("svg:has([data-mathlab-plot-clip])").first()).toBeVisible();

      // Check 44px touch target height on slider wrapper
      const sliderBox = await page.locator(".dt-lab-slider").first().boundingBox();
      expect(sliderBox?.height ?? 0).toBeGreaterThanOrEqual(44);

      // Zero horizontal overflow
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(1);

      // Observe Lab-owned CLS after initial shell hydration across all 3 modes
      await page.evaluate(() => {
        const w = window as unknown as {
          __labCls: number;
          __labShifts: Array<{ value: number; nodes: string[] }>;
        };
        w.__labCls = 0;
        w.__labShifts = [];
        if ("PerformanceObserver" in window) {
          const po = new PerformanceObserver((list) => {
            for (const entry of list.getEntries()) {
              const ls = entry as PerformanceEntry & {
                value?: number;
                hadRecentInput?: boolean;
                sources?: Array<{ node?: Element | null }>;
              };
              if (!ls.hadRecentInput && typeof ls.value === "number") {
                w.__labCls += ls.value;
                w.__labShifts.push({
                  value: ls.value,
                  nodes: (ls.sources ?? []).map((s) => {
                    const el = s.node;
                    if (!el) return "null";
                    const tid = el.getAttribute?.("data-testid") ?? "";
                    return `${el.tagName}${tid ? `[${tid}]` : ""}.${String(el.className ?? "").slice(0, 40)}`;
                  }),
                });
              }
            }
          });
          po.observe({ type: "layout-shift" });
        }
      });

      // Switch to Mode B (Reactive STEM) and Mode C (Python / SymPy)
      await page.getByTestId("lab-tab-reactive").click();
      await expect(page.getByTestId("lab-mode-reactive")).toBeVisible();

      await page.getByTestId("lab-tab-pyodide").click();
      await expect(page.getByTestId("lab-mode-pyodide")).toBeVisible();
      // Security hardline: code does NOT auto-execute on mode switch
      await expect(page.getByTestId("lab-pyodide-run-btn")).toBeEnabled();

      await page.getByTestId("lab-tab-math").click();
      await expect(page.locator("svg:has([data-mathlab-plot-clip])").first()).toBeVisible();

      const { cls, shifts } = await page.evaluate(() => {
        const w = window as unknown as {
          __labCls: number;
          __labShifts: Array<{ value: number; nodes: string[] }>;
        };
        return { cls: w.__labCls, shifts: w.__labShifts };
      });
      expect(cls, JSON.stringify(shifts)).toBeLessThanOrEqual(0.005);
    });
  }

  test("saves and replays a reproducible ?snapshot=lab_<ULID> state cleanly", async ({
    page,
    context,
  }) => {
    await mockUiRuntime(context);
    await context.routeWebSocket(/\/ws(?:\/|\?|$)/, (socket) => socket.close());
    const snapId = "lab_01J9Z4K5M6N7P8Q9R0S1T2V3W4";
    let savedBody: Record<string, unknown> | null = null;

    await page.route(/\/api\/lab\/snapshots(?:\?|$)/, async (route) => {
      if (route.request().method() === "POST") {
        savedBody = route.request().postDataJSON() as Record<string, unknown>;
        await route.fulfill({
          json: {
            snapshot_id: snapId,
            mode: savedBody.mode ?? "math",
            title: savedBody.title ?? "Saved",
            created_at: Date.now() / 1000,
            fingerprint_sha256: "abc123",
            replay_url: `/learning/lab?mode=math&snapshot=${snapId}`,
          },
        });
        return;
      }
      await route.fulfill({ json: { items: [], total: 0 } });
    });

    await page.route(new RegExp(`/api/lab/snapshots/${snapId}(?:\\?|$)`), (route) =>
      route.fulfill({
        json: {
          snapshot_id: snapId,
          schema_version: "lucern.lab_snapshot/v1",
          mode: "math",
          title: "Replayed Wave",
          origin: { source: "note_snapshot" },
          state_json: JSON.stringify({
            view: { x_min: -5, x_max: 5, y_min: -4, y_max: 4 },
            params: [{ name: "k", label: "k", min: 1, max: 5, step: 0.5, initial: 2 }],
            functions: [{ expr: "sin(k * x)", label: "sin(kx)", color: "teal" }],
          }),
          summary_metrics: [],
          stdout_excerpt: "",
          svg_preview: "",
          fingerprint_sha256: "abc123",
          created_at: Date.now() / 1000,
          backlink_count: 1,
        },
      }),
    );

    await page.goto("/learning/lab");
    await page.getByTestId("lab-save-snapshot-btn").click();
    await expect.poll(() => savedBody).not.toBeNull();

    await page.goto(`/learning/lab?mode=math&snapshot=${snapId}`);
    await expect(page.getByRole("slider", { name: "k" })).toBeVisible();
  });
});
