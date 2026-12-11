import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";

type ThemeMode = "light" | "dark";

interface RenderedDocs {
  S1_zhao_shuang: string;
  analytic2d_parabola_focal_chord: string;
  u_prob_discrete_pmf: string;
  S5_cube_3pt_section: string;
  chat_offline_mb_cube: string;
  intl_en_interactive: string;
  l4_hide_unknowns_zh: string;
  l4_hide_unknowns_en: string;
  l4_honest_degradation_zh: string;
  l4_honest_degradation_en: string;
}

const REPRESENTATIVE_SCENES: ReadonlyArray<{
  key: keyof Pick<
    RenderedDocs,
    | "S1_zhao_shuang"
    | "analytic2d_parabola_focal_chord"
    | "u_prob_discrete_pmf"
    | "S5_cube_3pt_section"
    | "chat_offline_mb_cube"
    | "intl_en_interactive"
  >;
  is3d: boolean;
}> = [
  { key: "S1_zhao_shuang", is3d: false },
  { key: "analytic2d_parabola_focal_chord", is3d: false },
  { key: "u_prob_discrete_pmf", is3d: false },
  { key: "S5_cube_3pt_section", is3d: true },
  { key: "chat_offline_mb_cube", is3d: true },
  { key: "intl_en_interactive", is3d: false },
];

const THEMES: readonly ThemeMode[] = ["light", "dark"];
const VIEWPORTS: readonly number[] = [390, 720, 820, 1440];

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

function renderAuditDocs(): RenderedDocs {
  const { repoRoot, dtSrc, pythonBin } = resolveRepoPaths();
  const pyScript = [
    "import json, sys",
    "from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene",
    "from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html",
    "from deeptutor.learning.atlas.kit_v2.geom_motherboards import instantiate_motherboard",
    "from deeptutor.learning.whiteboard_compiler import compile_international_whiteboard_deck",
    "from deeptutor.visualizers.geom_interceptor import intercept_geom_v1_payload",
    "s1 = get_geom_scene('j_math.u08.t09.s1.zhaoshuang')",
    "up = get_geom_scene('u_prob.u02.t01.discrete_pmf_norm')",
    "s5 = get_geom_scene('h_math.u07.cube_3pt_section')",
    "assert s1 and up and s5",
    "mb_para = instantiate_motherboard('mb_parabola_focal_chord', lang='zh')",
    "chat_res = intercept_geom_v1_payload(json.dumps({'geom_template_id': 'mb_cube_three_point_section', 'lang': 'zh'}), attempt=1)",
    "assert chat_res.intercepted and chat_res.report.ok",
    "intl_deck = compile_international_whiteboard_deck('intl_ap_calc_bc.u01.k05')",
    "assert intl_deck and intl_deck.pinned_lab and intl_deck.pinned_lab.html",
    "hu_zh = instantiate_motherboard('mb_triangle_sss_altitude', lang='zh', hide_unknowns=True)",
    "hu_en = instantiate_motherboard('mb_triangle_sss_altitude', lang='en', hide_unknowns=True)",
    "hd_zh = intercept_geom_v1_payload(json.dumps({'geom_template_id': 'mb_triangle_sss_altitude', 'params': {'a': 3.0, 'b': 3.0, 'c': 9.5}, 'lang': 'zh'}), attempt=3)",
    "hd_en = intercept_geom_v1_payload(json.dumps({'geom_template_id': 'mb_triangle_sss_altitude', 'params': {'a': 3.0, 'b': 3.0, 'c': 9.5}, 'lang': 'en'}), attempt=3)",
    "assert hd_zh.honest_degradation and hd_en.honest_degradation",
    "out = {",
    "  'S1_zhao_shuang': render_geom_scene_html(s1, lang='zh'),",
    "  'analytic2d_parabola_focal_chord': render_geom_scene_html(mb_para, lang='zh'),",
    "  'u_prob_discrete_pmf': render_geom_scene_html(up, lang='zh'),",
    "  'S5_cube_3pt_section': render_geom_scene_html(s5, lang='zh'),",
    "  'chat_offline_mb_cube': chat_res.report.data,",
    "  'intl_en_interactive': intl_deck.pinned_lab.html,",
    "  'l4_hide_unknowns_zh': render_geom_scene_html(hu_zh, lang='zh'),",
    "  'l4_hide_unknowns_en': render_geom_scene_html(hu_en, lang='en'),",
    "  'l4_honest_degradation_zh': hd_zh.report.data,",
    "  'l4_honest_degradation_en': hd_en.report.data,",
    "}",
    "sys.stdout.write(json.dumps(out, ensure_ascii=False))",
  ].join("\n");

  const existingPp = process.env.PYTHONPATH || "";
  const pp = existingPp ? `${dtSrc}${path.delimiter}${existingPp}` : dtSrc;
  const raw = execFileSync(pythonBin, ["-B", "-c", pyScript], {
    cwd: repoRoot,
    env: { ...process.env, PYTHONPATH: pp, PYTHONIOENCODING: "utf-8" },
    maxBuffer: 16 * 1024 * 1024,
    encoding: "utf8",
  });
  return JSON.parse(raw) as RenderedDocs;
}

function injectNonce(html: string, nonce: string): string {
  const meta = `<meta name="lucern-kit-nonce" content="${nonce}">`;
  return /<meta\s+name="lucern-kit-nonce"/i.test(html)
    ? html.replace(/(<meta\s+name="lucern-kit-nonce"\s+content=")[^"]*(")/i, `$1${nonce}$2`)
    : html.replace(/<head>/i, `<head>${meta}`);
}

async function mountSandboxedIframe(
  page: Page,
  srcDoc: string,
  nonce: string,
  viewportWidth: number,
  { waitReady = true }: { waitReady?: boolean } = {},
): Promise<{ errors: string[]; frame: FrameLocator }> {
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

  await page.setViewportSize({ width: viewportWidth, height: 900 });
  await page.setContent(
    `<!DOCTYPE html><html><body style="margin:0;padding:0;background:#f7f5f0">
      <iframe id="kit" sandbox="allow-scripts" style="display:block;width:${viewportWidth}px;height:680px;border:0"></iframe>
      <script>
        window.__msgs = [];
        window.addEventListener("message", (e) => {
          const f = document.getElementById("kit");
          if (!f || e.source !== f.contentWindow || !e.data) return;
          if (e.data.nonce === ${JSON.stringify(nonce)} || !e.data.nonce) {
            window.__msgs.push(e.data);
            if ((e.data.type === "lk:height" || e.data.type === "lucern-kit-height") && typeof e.data.height === "number") {
              f.style.height = Math.max(420, Math.ceil(e.data.height)) + "px";
            }
          }
        });
      </script>
    </body></html>`,
    { waitUntil: "load" },
  );

  await page.evaluate((doc) => {
    const f = document.getElementById("kit") as HTMLIFrameElement;
    f.srcdoc = doc;
  }, injectNonce(srcDoc, nonce));

  if (waitReady) {
    await page.waitForFunction(
      () =>
        (window as unknown as { __msgs: Array<{ type?: string }> }).__msgs.some(
          (m) => m.type === "lk:ready",
        ),
      undefined,
      { timeout: 10_000 },
    );
  }
  return { errors, frame: page.frameLocator("#kit") };
}

async function applyTheme(page: Page, frame: FrameLocator, theme: ThemeMode, nonce: string): Promise<void> {
  await frame.locator(":root").evaluate((el, th) => {
    (el as HTMLElement).dataset.theme = th;
  }, theme);
  await page.evaluate(
    ({ th, n }) => {
      const f = document.getElementById("kit") as HTMLIFrameElement;
      f.contentWindow?.postMessage({ v: 2, type: "lk:theme", theme: th, nonce: n }, "*");
      f.contentWindow?.postMessage({ type: "lucern-theme", theme: th, nonce: n }, "*");
    },
    { th: theme, n: nonce },
  );
  await page.waitForTimeout(45);
}

interface L2AuditResult {
  ok: boolean;
  reason: string;
  overlaps: string[];
  minSvgFontPx: number;
  minPrimaryFontPx: number;
  nanHits: string[];
  rawDollar: boolean;
  shapeCount: number;
  scrollHeight: number;
  innerHeight: number;
}

async function runL2DomAndBBoxCheck(frame: FrameLocator, label: string): Promise<void> {
  const res = await frame.locator(":root").evaluate((): L2AuditResult => {
    const svg = document.querySelector<SVGSVGElement>("svg.ve-svg");
    if (!svg) {
      return {
        ok: false,
        reason: "Missing svg.ve-svg",
        overlaps: [],
        minSvgFontPx: 0,
        minPrimaryFontPx: 0,
        nanHits: [],
        rawDollar: false,
        shapeCount: 0,
        scrollHeight: document.documentElement.scrollHeight,
        innerHeight: window.innerHeight,
      };
    }

    const shapes = [...svg.querySelectorAll("path, polygon, circle, ellipse, rect, line, polyline")].filter((el) => {
      const st = getComputedStyle(el);
      if (st.display === "none" || st.visibility === "hidden") return false;
      const r = el.getBoundingClientRect();
      return r.width > 0.2 || r.height > 0.2;
    });

    const rootCtm = svg.getCTM();
    const invRootCtm = rootCtm ? rootCtm.inverse() : null;
    const textEls = [...svg.querySelectorAll<SVGTextElement>("text")].filter((el) => {
      if (el.parentElement?.closest("text")) return false;
      const txt = (el.textContent ?? "").trim();
      const st = getComputedStyle(el);
      return Boolean(txt) && st.display !== "none" && st.visibility !== "hidden" && parseFloat(st.opacity || "1") > 0;
    });

    let minSvgFontPx = Infinity;
    const boxes: Array<{ text: string; x0: number; y0: number; x1: number; y1: number }> = [];
    for (const el of textEls) {
      const fontPx = parseFloat(getComputedStyle(el).fontSize || "0");
      if (fontPx < minSvgFontPx) minSvgFontPx = fontPx;

      const bb = el.getBBox();
      if (bb.width <= 0 || bb.height <= 0) continue;
      const elCtm = el.getCTM();
      let x0 = bb.x;
      let y0 = bb.y;
      let x1 = bb.x + bb.width;
      let y1 = bb.y + bb.height;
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
      boxes.push({ text: (el.textContent ?? "").trim(), x0, y0, x1, y1 });
    }

    const overlaps: string[] = [];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i];
        const b = boxes[j];
        const ow = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0));
        const oh = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
        if (ow * oh > 2.0) {
          overlaps.push(`"${a.text}" vs "${b.text}" (${(ow * oh).toFixed(2)}px^2)`);
        }
      }
    }

    let minPrimaryFontPx = Infinity;
    document.querySelectorAll(".kit-head h1, .lk-kpi-bar, .ctrl-bar label").forEach((el) => {
      const f = parseFloat(getComputedStyle(el).fontSize || "0");
      if (f > 0 && f < minPrimaryFontPx) minPrimaryFontPx = f;
    });

    const nanHits: string[] = [];
    document.querySelectorAll(".lk-kpi b, svg.ve-svg text, [data-ctrl-bar] strong").forEach((el) => {
      const t = (el.textContent ?? "").trim();
      if (/(?<![A-Za-z0-9_])(?:NaN|-?Infinity)(?![A-Za-z0-9_])/i.test(t)) {
        nanHits.push(t);
      }
    });

    return {
      ok: true,
      reason: "",
      overlaps,
      minSvgFontPx: Number.isFinite(minSvgFontPx) ? minSvgFontPx : 12,
      minPrimaryFontPx: Number.isFinite(minPrimaryFontPx) ? minPrimaryFontPx : 12,
      nanHits,
      rawDollar: (document.body.innerText || "").includes("$"),
      shapeCount: shapes.length,
      scrollHeight: document.documentElement.scrollHeight,
      innerHeight: window.innerHeight,
    };
  });

  expect(res.ok, `${label}: ${res.reason}`).toBe(true);
  expect(res.shapeCount, `${label}: collapsed SVG`).toBeGreaterThanOrEqual(1);
  expect(res.overlaps, `${label}: SVG text getBBox overlaps`).toEqual([]);
  expect(res.minSvgFontPx, `${label}: SVG text font < 11px`).toBeGreaterThanOrEqual(11);
  expect(res.minPrimaryFontPx, `${label}: primary font < 12px`).toBeGreaterThanOrEqual(12);
  expect(res.nanHits, `${label}: NaN/Infinity leaked`).toEqual([]);
  expect(res.rawDollar, `${label}: raw '$' leaked`).toBe(false);
  expect(res.scrollHeight, `${label}: iframe overflow`).toBeLessThanOrEqual(res.innerHeight + 4);
}

async function assertNoCollapseOrNan(frame: FrameLocator, label: string): Promise<void> {
  const res = await frame.locator(":root").evaluate(() => {
    const svg = document.querySelector<SVGSVGElement>("svg.ve-svg");
    if (!svg) return { hasSvg: false, shapeCount: 0, nanHits: ["Missing svg.ve-svg"] };
    const shapes = [...svg.querySelectorAll("path, polygon, circle, ellipse, rect, line, polyline")].filter((el) => {
      const st = getComputedStyle(el);
      if (st.display === "none" || st.visibility === "hidden") return false;
      const r = el.getBoundingClientRect();
      return r.width > 0.2 || r.height > 0.2;
    });
    const nanHits: string[] = [];
    document.querySelectorAll(".lk-kpi b, svg.ve-svg text, [data-ctrl-bar] strong").forEach((el) => {
      const t = (el.textContent ?? "").trim();
      if (/(?<![A-Za-z0-9_])(?:NaN|-?Infinity)(?![A-Za-z0-9_])/i.test(t)) {
        nanHits.push(t);
      }
    });
    return { hasSvg: true, shapeCount: shapes.length, nanHits };
  });

  expect(res.hasSvg, `${label}: missing svg.ve-svg`).toBe(true);
  expect(res.shapeCount, `${label}: SVG collapsed`).toBeGreaterThanOrEqual(1);
  expect(res.nanHits, `${label}: NaN/Infinity`).toEqual([]);
}

test.describe("Batch G7 Track T3 L2/L3/L4 Visual & Interaction QA Pyramid", () => {
  let docs: RenderedDocs;

  test.beforeAll(() => {
    docs = renderAuditDocs();
  });

  for (const scene of REPRESENTATIVE_SCENES) {
    test(`L2 DOM & BBox: ${scene.key} across Light/Dark x 4 viewports (390/720/820/1440)`, async ({ page }) => {
      const html = docs[scene.key];
      const nonce = `l2-${scene.key}`;
      for (const vp of VIEWPORTS) {
        const { errors, frame } = await mountSandboxedIframe(page, html, nonce, vp);
        await page.waitForTimeout(40);
        for (const theme of THEMES) {
          await applyTheme(page, frame, theme, nonce);
          await runL2DomAndBBoxCheck(frame, `${scene.key}[${theme}@${vp}px]`);
        }
        expect(errors, `${scene.key}@${vp}px errors`).toEqual([]);
      }
    });
  }

  for (const scene of REPRESENTATIVE_SCENES) {
    test(`L3 Slider Min/Mid/Max${scene.is3d ? " & 6-Drag 3D Arcball" : ""} Fuzzing: ${scene.key}`, async ({
      page,
    }) => {
      const html = docs[scene.key];
      const nonce = `l3-${scene.key}`;
      const { errors, frame } = await mountSandboxedIframe(page, html, nonce, 820);

      const sliderCount = await frame.locator('input[type="range"]').count();
      expect(sliderCount, `${scene.key}: expected >= 1 slider`).toBeGreaterThanOrEqual(1);

      for (let idx = 0; idx < sliderCount; idx++) {
        const slider = frame.locator('input[type="range"]').nth(idx);
        const bounds = await slider.evaluate((el) => {
          const inp = el as HTMLInputElement;
          const lo = parseFloat(inp.min || "0");
          const hi = parseFloat(inp.max || "10");
          const step = parseFloat(inp.step || "0.1") || 0.1;
          const rawMid = (lo + hi) / 2;
          const mid = Math.round((rawMid - lo) / step) * step + lo;
          return { lo: String(lo), mid: String(Number(mid.toFixed(6))), hi: String(hi) };
        });

        for (const [tag, val] of [
          ["min", bounds.lo],
          ["mid", bounds.mid],
          ["max", bounds.hi],
        ] as const) {
          await slider.evaluate((el, v) => {
            const inp = el as HTMLInputElement;
            inp.value = v;
            inp.dispatchEvent(new Event("input", { bubbles: true }));
            inp.dispatchEvent(new Event("change", { bubbles: true }));
          }, val);
          await page.waitForTimeout(24);
          await assertNoCollapseOrNan(frame, `${scene.key}:slider[${idx}]=${tag}(${val})`);
        }
      }

      if (scene.is3d) {
        const svgBox = await frame.locator("svg.ve-svg").boundingBox();
        expect(svgBox).not.toBeNull();
        const cx = svgBox!.x + svgBox!.width * 0.5;
        const cy = svgBox!.y + svgBox!.height * 0.5;

        // Deterministic PRNG (6 random azimuth/elevation drags)
        let seed = 20261209;
        const nextRand = (): number => {
          seed = (seed * 1664525 + 1013904223) >>> 0;
          return seed / 0x100000000;
        };

        for (let drag = 0; drag < 6; drag++) {
          const dx = Math.round((nextRand() - 0.5) * 140);
          const dy = Math.round((nextRand() - 0.5) * 100);
          await page.mouse.move(cx, cy);
          await page.mouse.down();
          for (let step = 1; step <= 5; step++) {
            await page.mouse.move(cx + (dx * step) / 5, cy + (dy * step) / 5);
            await page.waitForTimeout(12);
          }
          await page.mouse.up();
          await page.waitForTimeout(30);
          await assertNoCollapseOrNan(frame, `${scene.key}:arcball_drag_${drag}`);
        }
      }

      expect(errors, `${scene.key} L3 errors`).toEqual([]);
    });
  }

  test("L4 Semantic Consistency (hide_unknowns=True) & Honest Degradation (attempt >= 3)", async ({ page }) => {
    for (const caseSpec of [
      {
        key: "l4_hide_unknowns_zh" as const,
        badge: "直觉图示（非证明）",
      },
      {
        key: "l4_hide_unknowns_en" as const,
        badge: "Intuition Diagram (Not a Proof)",
      },
    ]) {
      const nonce = caseSpec.key;
      const { errors, frame } = await mountSandboxedIframe(page, docs[caseSpec.key], nonce, 720);
      await expect(frame.locator('[data-intuition-badge="1"]')).toHaveText(caseSpec.badge);
      const kpiTexts = await frame.locator(".lk-kpi b").allTextContents();
      expect(kpiTexts.some((t) => t.trim() === "?")).toBe(true);
      expect(errors, `${caseSpec.key} errors`).toEqual([]);
    }

    for (const hdKey of ["l4_honest_degradation_zh", "l4_honest_degradation_en"] as const) {
      const { errors, frame } = await mountSandboxedIframe(page, docs[hdKey], hdKey, 720, { waitReady: false });
      await expect(frame.locator('[data-honest-degradation="true"]')).toBeVisible();
      await expect(frame.locator("svg")).toHaveCount(0);
      const bodyText = await frame.locator("body").innerText();
      expect(bodyText).not.toContain("$");
      expect(errors, `${hdKey} errors`).toEqual([]);
    }
  });
});
