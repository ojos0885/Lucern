import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const FLAGSHIPS = [
  { key: "S1", sceneId: "j_math.u08.t09.s1.zhaoshuang", title: "赵爽弦图" },
  { key: "S2", sceneId: "j_math.u06.t11.s3.hand_in_hand", title: "双等边三角形手拉手" },
  { key: "S3a", sceneId: "j_math.u12.apollonius_circle", title: "阿波罗尼斯圆" },
  { key: "S3b", sceneId: "j_math.u06.t09.general_horse", title: "将军饮马" },
  { key: "S4", sceneId: "j_math.u12.t07.power_of_point", title: "圆幂定理与弦切角" },
  { key: "M1", sceneId: "h_math.u11.t06.parabola_focal_chord", title: "抛物线焦点弦" },
  { key: "M2", sceneId: "h_math.u12.t04.arith_seq_dual", title: "等差数列两张图" },
  { key: "M3", sceneId: "h_math.u11.t07.parabola_optics", title: "抛物线光学反射" },
] as const;

const THEMES = ["light", "dark"] as const;

let flagshipHtmlById: Record<string, string> = {};

function resolveRepoPaths(): { repoRoot: string; dtSrc: string; pythonBin: string } {
  const candidates = [
    path.resolve(__dirname, "../../.."),
    path.resolve(process.cwd(), ".."),
    process.cwd(),
  ];
  for (const dtSrc of candidates) {
    const hostPy = path.join(dtSrc, "deeptutor", "learning", "atlas", "kit_v2", "geom_html_host.py");
    if (fs.existsSync(hostPy)) {
      const repoRoot = path.dirname(dtSrc);
      const venvWin = path.join(dtSrc, ".venv", "Scripts", "python.exe");
      const venvPosix = path.join(dtSrc, ".venv", "bin", "python");
      const pythonBin = fs.existsSync(venvWin)
        ? venvWin
        : fs.existsSync(venvPosix)
          ? venvPosix
          : "python";
      return { repoRoot, dtSrc, pythonBin };
    }
  }
  throw new Error("Could not locate dt-src/deeptutor/learning/atlas/kit_v2/geom_html_host.py");
}

function renderAllFlagshipHtmls(): Record<string, string> {
  const { repoRoot, dtSrc, pythonBin } = resolveRepoPaths();
  const idsJson = JSON.stringify(FLAGSHIPS.map((f) => f.sceneId));
  const pyScript = [
    "import json, sys",
    "from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene",
    "from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html",
    "ids = json.loads(sys.argv[1])",
    "out = {}",
    "for sid in ids:",
    "    sc = get_geom_scene(sid)",
    "    assert sc is not None, f'Missing scene {sid}'",
    "    out[sid] = render_geom_scene_html(sc)",
    "sys.stdout.write(json.dumps(out, ensure_ascii=False))",
  ].join("\n");

  const existingPp = process.env.PYTHONPATH || "";
  const pp = existingPp ? `${dtSrc}${path.delimiter}${existingPp}` : dtSrc;
  const raw = execFileSync(pythonBin, ["-B", "-c", pyScript, idsJson], {
    cwd: repoRoot,
    env: { ...process.env, PYTHONPATH: pp, PYTHONIOENCODING: "utf-8" },
    maxBuffer: 16 * 1024 * 1024,
    encoding: "utf8",
  });
  return JSON.parse(raw) as Record<string, string>;
}

async function loadSceneHtml(
  page: Page,
  html: string,
  theme: (typeof THEMES)[number],
): Promise<{ errors: string[] }> {
  const errors: string[] = [];
  page.removeAllListeners("console");
  page.removeAllListeners("pageerror");
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      errors.push(`console.error: ${msg.text()}`);
    }
  });
  page.on("pageerror", (err) => {
    errors.push(`pageerror: ${err.message}`);
  });

  await page.setContent(html, { waitUntil: "load" });
  await page.evaluate((th) => {
    document.documentElement.dataset.theme = th;
    window.postMessage({ type: "lucern-theme", theme: th }, "*");
  }, theme);
  await page.waitForSelector('html[data-lucern-geom="v1"] svg.ve-svg');
  await page.waitForTimeout(80);
  return { errors };
}

async function auditSvgLabelsAndReadouts(page: Page, label: string): Promise<void> {
  const result = await page.evaluate(() => {
    const svg = document.querySelector<SVGSVGElement>("svg.ve-svg");
    if (!svg) return { ok: false, reason: "Missing svg.ve-svg", overlaps: [], minFontPx: 0, nanHits: [] };

    const svgRect = svg.getBoundingClientRect();
    if (svgRect.width <= 0 || svgRect.height <= 0) {
      return { ok: false, reason: "Zero-size SVG", overlaps: [], minFontPx: 0, nanHits: [] };
    }

    const rootCtm = svg.getCTM();
    const invRootCtm = rootCtm ? rootCtm.inverse() : null;

    const textEls = [...svg.querySelectorAll<SVGTextElement>("text")].filter((el) => {
      const txt = (el.textContent ?? "").trim();
      const st = getComputedStyle(el);
      return Boolean(txt) && st.display !== "none" && st.visibility !== "hidden";
    });

    let minFontPx = Infinity;
    const boxes: Array<{ text: string; x0: number; y0: number; x1: number; y1: number; fontPx: number }> = [];

    for (const el of textEls) {
      const fontPx = parseFloat(getComputedStyle(el).fontSize || "0");
      if (fontPx < minFontPx) minFontPx = fontPx;

      const bb = el.getBBox();
      const elCtm = el.getCTM();
      if (elCtm && invRootCtm) {
        const m = invRootCtm.multiply(elCtm);
        const corners = [
          new DOMPoint(bb.x, bb.y).matrixTransform(m),
          new DOMPoint(bb.x + bb.width, bb.y).matrixTransform(m),
          new DOMPoint(bb.x, bb.y + bb.height).matrixTransform(m),
          new DOMPoint(bb.x + bb.width, bb.y + bb.height).matrixTransform(m),
        ];
        const xs = corners.map((c) => c.x);
        const ys = corners.map((c) => c.y);
        boxes.push({
          text: (el.textContent ?? "").trim(),
          x0: Math.min(...xs),
          y0: Math.min(...ys),
          x1: Math.max(...xs),
          y1: Math.max(...ys),
          fontPx,
        });
      } else {
        boxes.push({
          text: (el.textContent ?? "").trim(),
          x0: bb.x,
          y0: bb.y,
          x1: bb.x + bb.width,
          y1: bb.y + bb.height,
          fontPx,
        });
      }
    }

    const overlaps: string[] = [];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i];
        const b = boxes[j];
        const ow = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0));
        const oh = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
        const area = ow * oh;
        if (area > 0) {
          overlaps.push(`"${a.text}" vs "${b.text}" (${area.toFixed(2)}px^2)`);
        }
      }
    }

    const nanHits: string[] = [];
    document.querySelectorAll(".lk-kpi b, svg.ve-svg text").forEach((el) => {
      const t = (el.textContent ?? "").trim();
      if (/\bNaN\b|Infinity/i.test(t)) {
        nanHits.push(t);
      }
    });

    const rawDollar = (document.body.innerText || "").includes("$");

    return {
      ok: true,
      reason: "",
      textCount: boxes.length,
      minFontPx: Number.isFinite(minFontPx) ? minFontPx : 12,
      overlaps,
      nanHits,
      rawDollar,
    };
  });

  expect(result.ok, `${label}: ${result.reason}`).toBe(true);
  expect(result.overlaps, `${label}: SVGTextElement getBBox overlap`).toEqual([]);
  expect(result.minFontPx, `${label}: min computed fontSize < 12px`).toBeGreaterThanOrEqual(12);
  expect(result.nanHits, `${label}: NaN/Infinity leaked into DOM`).toEqual([]);
  expect(result.rawDollar, `${label}: raw '$' leaked into DOM`).toBe(false);
}

test.describe("Batch G3 L2+L3 Playwright Visual & Continuous Drag Audit", () => {
  test.beforeAll(() => {
    flagshipHtmlById = renderAllFlagshipHtmls();
  });

  for (const spec of FLAGSHIPS) {
    for (const theme of THEMES) {
      test(`${spec.key} (${spec.sceneId}) [${theme}] renders with 0 label overlaps, >=12px font, and 0 errors`, async ({
        page,
      }) => {
        const html = flagshipHtmlById[spec.sceneId];
        expect(html).toBeTruthy();

        const { errors } = await loadSceneHtml(page, html, theme);
        await auditSvgLabelsAndReadouts(page, `${spec.key}[${theme}]`);
        expect(errors, `${spec.key}[${theme}] console/page errors`).toEqual([]);
      });
    }
  }

  test("10-step continuous drag & slider sweeps across flagships (incl. S4 Delta<0 & M1 4-orientations)", async ({
    page,
  }) => {
    // 1. S4 continuous sweep crossing Delta < 0 -> Delta > 0 -> Delta < 0 (0 NaN, 0 branch flip)
    {
      const html = flagshipHtmlById["j_math.u12.t07.power_of_point"];
      const { errors } = await loadSceneHtml(page, html, "light");

      // Set R = 1.8 via second slider so critical angle is ~17.46 deg
      await page.evaluate(() => {
        const sliders = [...document.querySelectorAll<HTMLInputElement>("input.lk-slider")];
        if (sliders[1]) {
          sliders[1].value = "1.8";
          sliders[1].dispatchEvent(new Event("input", { bubbles: true }));
        }
      });

      const angles = [-25, -20, -15, -10, -4, 4, 10, 15, 20, 25];
      let prevA: { cx: number; cy: number } | null = null;
      let sawDefined = false;
      let sawUndefined = false;

      for (const ang of angles) {
        await page.evaluate((val) => {
          const sliders = [...document.querySelectorAll<HTMLInputElement>("input.lk-slider")];
          sliders[0].value = String(val);
          sliders[0].dispatchEvent(new Event("input", { bubbles: true }));
        }, ang);
        await page.waitForTimeout(25);

        await auditSvgLabelsAndReadouts(page, `S4_sweep(deg=${ang})`);

        const state = await page.evaluate(() => {
          const kpis = [...document.querySelectorAll(".lk-kpi b")].map((el) => (el.textContent ?? "").trim());
          // Point circles have fill and r="3.5" or "4.5"; check count & A/B positions via label text
          const labels = [...document.querySelectorAll<SVGTextElement>("svg.ve-svg text")].map((t) => ({
            txt: (t.textContent ?? "").trim(),
            x: parseFloat(t.getAttribute("x") || "0"),
            y: parseFloat(t.getAttribute("y") || "0"),
          }));
          return { kpis, labels };
        });

        const hasA = state.labels.find((l) => l.txt === "A");
        if (Math.abs(ang) < 17) {
          sawDefined = true;
          expect(hasA, `S4 deg=${ang}: expected secant intersection A`).toBeTruthy();
          if (hasA && prevA) {
            const jump = Math.hypot(hasA.x - prevA.cx, hasA.y - prevA.cy);
            // Smooth 5-deg step must not branch-flip across the circle
            expect(jump, `S4 branch flip detected at deg=${ang}`).toBeLessThan(120);
          }
          if (hasA) prevA = { cx: hasA.x, cy: hasA.y };
        } else {
          sawUndefined = true;
          expect(hasA, `S4 deg=${ang}: expected A hidden when Delta < 0`).toBeFalsy();
          expect(state.kpis[0]).not.toMatch(/NaN/i);
        }
      }
      expect(sawDefined && sawUndefined).toBe(true);
      expect(errors).toEqual([]);
    }

    // 2. M1 switching all 4 parabola orientations (right / left / up / down) + 10-step angle sweep
    {
      const html = flagshipHtmlById["h_math.u11.t06.parabola_focal_chord"];
      const { errors } = await loadSceneHtml(page, html, "dark");

      for (const ori of ["right", "left", "up", "down"] as const) {
        await page.click(`.lk-seg button[data-val="${ori}"]`);
        await page.waitForTimeout(40);
        await auditSvgLabelsAndReadouts(page, `M1(${ori})`);

        const kpis = await page.evaluate(() =>
          [...document.querySelectorAll(".lk-kpi b")].map((el) => parseFloat((el.textContent ?? "").trim())),
        );
        expect(kpis).toHaveLength(3);
        expect(Math.abs(kpis[0] - kpis[1]), `M1(${ori}): 1/|AF|+1/|BF| != 2/p`).toBeLessThan(1e-3);
      }

      // 10-step sweep of focal chord angle alpha_deg
      for (let step = 0; step < 10; step++) {
        const ang = 45 + step * 10;
        await page.evaluate((val) => {
          const sliders = [...document.querySelectorAll<HTMLInputElement>("input.lk-slider")];
          sliders[1].value = String(val);
          sliders[1].dispatchEvent(new Event("input", { bubbles: true }));
        }, ang);
        await page.waitForTimeout(20);
        await auditSvgLabelsAndReadouts(page, `M1_sweep(${ang})`);
      }
      expect(errors).toEqual([]);
    }

    // 3. Pointer drag 10-step continuous drag on draggable point handles ([data-drag-node]) across S2/S3a/S3b/S4
    for (const dragSceneId of [
      "j_math.u06.t11.s3.hand_in_hand",
      "j_math.u12.apollonius_circle",
      "j_math.u06.t09.general_horse",
      "j_math.u12.t07.power_of_point",
    ]) {
      const html = flagshipHtmlById[dragSceneId];
      const { errors } = await loadSceneHtml(page, html, "light");

      const handle = page.locator("svg.ve-svg [data-drag-node]").first();
      await expect(handle).toBeVisible();
      const beforeState = await page.evaluate(() => {
        const el = document.querySelector<SVGCircleElement>("svg.ve-svg [data-drag-node]");
        const kpis = [...document.querySelectorAll(".lk-kpi b")].map((b) => (b.textContent ?? "").trim());
        return {
          cx: parseFloat(el?.getAttribute("cx") || "0"),
          cy: parseFloat(el?.getAttribute("cy") || "0"),
          kpis,
        };
      });
      const box = await handle.boundingBox();
      expect(box).not.toBeNull();

      const startX = box!.x + box!.width * 0.5;
      const startY = box!.y + box!.height * 0.5;
      await page.mouse.move(startX, startY);
      await page.mouse.down();
      for (let s = 1; s <= 10; s++) {
        await page.mouse.move(startX + s * 4, startY - s * 2);
        await page.waitForTimeout(18);
      }
      await page.mouse.up();
      await page.waitForTimeout(40);

      const afterState = await page.evaluate(() => {
        const el = document.querySelector<SVGCircleElement>("svg.ve-svg [data-drag-node]");
        const kpis = [...document.querySelectorAll(".lk-kpi b")].map((b) => (b.textContent ?? "").trim());
        return {
          cx: parseFloat(el?.getAttribute("cx") || "0"),
          cy: parseFloat(el?.getAttribute("cy") || "0"),
          kpis,
        };
      });
      const movedDist = Math.hypot(afterState.cx - beforeState.cx, afterState.cy - beforeState.cy);
      expect(movedDist, `drag:${dragSceneId} handle did not move`).toBeGreaterThan(2);
      if (
        dragSceneId === "j_math.u12.apollonius_circle" ||
        dragSceneId === "j_math.u06.t09.general_horse"
      ) {
        expect(
          afterState.kpis.join("|"),
          `drag:${dragSceneId} readouts did not update`,
        ).not.toEqual(beforeState.kpis.join("|"));
      }

      await auditSvgLabelsAndReadouts(page, `drag:${dragSceneId}`);
      expect(errors, `drag:${dragSceneId} console/page errors`).toEqual([]);
    }

    // 4. M2 presets (tie-max n0=6.5 & inverted staircase) + 10-step integer knife sweep
    {
      const html = flagshipHtmlById["h_math.u12.t04.arith_seq_dual"];
      const { errors } = await loadSceneHtml(page, html, "light");

      await page.click('[data-pill-group="presets"] button[data-val="tie_max_n65"]');
      await page.waitForTimeout(30);
      await auditSvgLabelsAndReadouts(page, "M2(tie_max_n65)");

      await page.click('[data-pill-group="presets"] button[data-val="inverted_staircase"]');
      await page.waitForTimeout(30);
      await auditSvgLabelsAndReadouts(page, "M2(inverted_staircase)");

      for (let n = 1; n <= 10; n++) {
        await page.evaluate((val) => {
          const sliders = [...document.querySelectorAll<HTMLInputElement>("input.lk-slider")];
          const nSlider = sliders[sliders.length - 1];
          nSlider.value = String(val);
          nSlider.dispatchEvent(new Event("input", { bubbles: true }));
        }, n);
        await page.waitForTimeout(15);
      }
      await auditSvgLabelsAndReadouts(page, "M2_sweep");
      expect(errors).toEqual([]);
    }
  });
});
