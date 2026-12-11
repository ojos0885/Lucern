import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SPATIAL3D_SCENES = [
  { key: "S5_cube_section", sceneId: "h_math.u07.cube_3pt_section" },
  { key: "Unfold_geodesic", sceneId: "h_math.u07.unfold_geodesic" },
  { key: "NaCl_cell", sceneId: "h_chem.u10.nacl_crystal_cell" },
  { key: "Surface3d_contours", sceneId: "u_calc.u08.quadric_paraboloid" },
  { key: "Helix3_vector3", sceneId: "h_phys.u10.lorentz_helix" },
] as const;

const THEMES = ["light", "dark"] as const;

let htmlBySceneId: Record<string, string> = {};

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

function renderSpatial3dHtmlDocs(): Record<string, string> {
  const { repoRoot, dtSrc, pythonBin } = resolveRepoPaths();
  const idsJson = JSON.stringify(SPATIAL3D_SCENES.map((s) => s.sceneId));
  const pyScript = [
    "import json, sys",
    "from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene",
    "from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html",
    "ids = json.loads(sys.argv[1])",
    "out = {}",
    "for sid in ids:",
    "    sc = get_geom_scene(sid)",
    "    assert sc is not None, f'Missing spatial3d scene {sid}'",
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
  await page.waitForSelector('html[data-lucern-geom="v1"] svg.ve-svg[data-engine="spatial3d"]');
  await page.waitForTimeout(80);
  return { errors };
}

async function auditSpatial3dDomAndLabels(page: Page, label: string): Promise<void> {
  const result = await page.evaluate(() => {
    const svg = document.querySelector<SVGSVGElement>('svg.ve-svg[data-engine="spatial3d"]');
    if (!svg) {
      return { ok: false, reason: "Missing spatial3d svg.ve-svg", overlaps: [], oob: [], minFontPx: 0, nanHits: [], rawDollar: false };
    }
    const vbAttr = (svg.getAttribute("viewBox") || "0 0 640 420").trim().split(/\s+/).map(Number);
    const [vx, vy, vw, vh] = vbAttr.length === 4 ? vbAttr : [0, 0, 640, 420];

    const rootCtm = svg.getCTM();
    const invRootCtm = rootCtm ? rootCtm.inverse() : null;
    const textEls = [...svg.querySelectorAll<SVGTextElement>("text")].filter((el) => {
      const txt = (el.textContent ?? "").trim();
      const st = getComputedStyle(el);
      return Boolean(txt) && st.display !== "none" && st.visibility !== "hidden";
    });

    let minFontPx = Infinity;
    const boxes: Array<{ text: string; x0: number; y0: number; x1: number; y1: number }> = [];
    const oob: string[] = [];

    for (const el of textEls) {
      const fontPx = parseFloat(getComputedStyle(el).fontSize || "0");
      if (fontPx < minFontPx) minFontPx = fontPx;

      const bb = el.getBBox();
      const elCtm = el.getCTM();
      let x0 = bb.x, y0 = bb.y, x1 = bb.x + bb.width, y1 = bb.y + bb.height;
      if (elCtm && invRootCtm) {
        const m = invRootCtm.multiply(elCtm);
        const corners = [
          new DOMPoint(bb.x, bb.y).matrixTransform(m),
          new DOMPoint(bb.x + bb.width, bb.y).matrixTransform(m),
          new DOMPoint(bb.x, bb.y + bb.height).matrixTransform(m),
          new DOMPoint(bb.x + bb.width, bb.y + bb.height).matrixTransform(m),
        ];
        x0 = Math.min(...corners.map((c) => c.x));
        y0 = Math.min(...corners.map((c) => c.y));
        x1 = Math.max(...corners.map((c) => c.x));
        y1 = Math.max(...corners.map((c) => c.y));
      }
      const txt = (el.textContent ?? "").trim();
      boxes.push({ text: txt, x0, y0, x1, y1 });
      if (x0 < vx - 2 || x1 > vx + vw + 2 || y0 < vy - 2 || y1 > vy + vh + 2) {
        oob.push(`"${txt}" [${x0.toFixed(1)},${y0.toFixed(1)},${x1.toFixed(1)},${y1.toFixed(1)}] outside [${vx},${vy},${vw},${vh}]`);
      }
    }

    const overlaps: string[] = [];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i];
        const b = boxes[j];
        const ow = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0));
        const oh = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
        if (ow * oh > 0) {
          overlaps.push(`"${a.text}" vs "${b.text}" (${(ow * oh).toFixed(2)}px^2)`);
        }
      }
    }

    const nanHits: string[] = [];
    document.querySelectorAll(".lk-kpi b, svg.ve-svg text, [data-ctrl-bar] strong").forEach((el) => {
      const t = (el.textContent ?? "").trim();
      if (/\bNaN\b|Infinity/i.test(t)) {
        nanHits.push(t);
      }
    });

    return {
      ok: true,
      reason: "",
      overlaps,
      oob,
      minFontPx: Number.isFinite(minFontPx) ? minFontPx : 12,
      nanHits,
      rawDollar: (document.body.innerText || "").includes("$"),
    };
  });

  expect(result.ok, `${label}: ${result.reason}`).toBe(true);
  expect(result.overlaps, `${label}: SVG label getBBox collisions`).toEqual([]);
  expect(result.oob, `${label}: SVG label OOB`).toEqual([]);
  expect(result.minFontPx, `${label}: font-size < 12px`).toBeGreaterThanOrEqual(12);
  expect(result.nanHits, `${label}: NaN/Infinity leaked`).toEqual([]);
  expect(result.rawDollar, `${label}: raw '$' leaked`).toBe(false);
}

test.describe("Batch G4 Spatial3D L2+L3 Playwright Visual & Arcball Audit", () => {
  test.beforeAll(() => {
    htmlBySceneId = renderSpatial3dHtmlDocs();
  });

  for (const spec of SPATIAL3D_SCENES) {
    for (const theme of THEMES) {
      test(`${spec.key} (${spec.sceneId}) [${theme}] renders with 0 label collisions, 0 OOB, >=12px font & 0 errors`, async ({
        page,
      }) => {
        const html = htmlBySceneId[spec.sceneId];
        expect(html).toBeTruthy();
        const { errors } = await loadSceneHtml(page, html, theme);
        await auditSpatial3dDomAndLabels(page, `${spec.key}[${theme}]`);
        expect(errors, `${spec.key}[${theme}] console/page errors`).toEqual([]);
      });
    }
  }

  test("S5 real pointer Arcball drag, 4 section presets (tri/quad/pent/hex) & 5 view presets", async ({ page }) => {
    const html = htmlBySceneId["h_math.u07.cube_3pt_section"];
    const { errors } = await loadSceneHtml(page, html, "light");

    // 1. Click all 4 S5 section presets
    const expectedNv: Record<string, string> = { tri: "3", quad: "4", pent: "5", hex: "6" };
    for (const pid of ["tri", "quad", "pent", "hex"] as const) {
      await page.click(`[data-pill-group="presets"] button[data-val="${pid}"]`);
      await page.waitForTimeout(40);
      const nvText = await page.locator('[data-readout-id="ro_nv"] b').textContent();
      expect(nvText?.trim()).toBe(expectedNv[pid]);
      await auditSpatial3dDomAndLabels(page, `S5_preset(${pid})`);
    }

    // 2. Click all 5 view preset pills
    for (const vp of ["front", "top", "left", "persp", "cavalier"] as const) {
      await page.click(`button[data-view-preset="${vp}"]`);
      await page.waitForTimeout(40);
      await expect(page.locator(`button[data-view-preset="${vp}"]`)).toHaveAttribute("aria-pressed", "true");
      await auditSpatial3dDomAndLabels(page, `S5_view(${vp})`);
    }

    // 3. Real pointer Arcball drag on empty canvas of <svg class="ve-svg">
    const svgBox = await page.locator("svg.ve-svg").boundingBox();
    expect(svgBox).not.toBeNull();
    const cx = svgBox!.x + svgBox!.width * 0.5;
    const cy = svgBox!.y + svgBox!.height * 0.5;

    const linesBefore = await page.evaluate(() =>
      [...document.querySelectorAll("svg.ve-svg g.lk3d-front line, svg.ve-svg g.lk3d-back line")]
        .map((l) => `${l.getAttribute("x1")},${l.getAttribute("y1")},${l.getAttribute("x2")},${l.getAttribute("y2")}`)
        .join(";"),
    );

    await page.mouse.move(cx - 20, cy + 10);
    await page.mouse.down();
    for (let s = 1; s <= 8; s++) {
      await page.mouse.move(cx - 20 + s * 10, cy + 10 - s * 7);
      await page.waitForTimeout(16);
    }
    await page.mouse.up();
    await page.waitForTimeout(60);

    await expect(page.locator('button[data-view-preset="cavalier"]')).toHaveAttribute("aria-pressed", "false");
    const linesAfter = await page.evaluate(() =>
      [...document.querySelectorAll("svg.ve-svg g.lk3d-front line, svg.ve-svg g.lk3d-back line")]
        .map((l) => `${l.getAttribute("x1")},${l.getAttribute("y1")},${l.getAttribute("x2")},${l.getAttribute("y2")}`)
        .join(";"),
    );
    expect(linesAfter).not.toEqual(linesBefore);

    await auditSpatial3dDomAndLabels(page, "S5_after_arcball_drag");
    expect(errors).toEqual([]);
  });
});
