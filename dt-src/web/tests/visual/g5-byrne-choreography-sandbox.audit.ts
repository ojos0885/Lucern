import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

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

function renderG5AuditDocs(): Record<string, string> {
  const { repoRoot, dtSrc, pythonBin } = resolveRepoPaths();
  const pyScript = [
    "import json, sys",
    "from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene",
    "from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html",
    "zs = dict(get_geom_scene('j_math.u08.t09.s1.zhaoshuang'))",
    "zs['sandbox_tools'] = ['segment', 'perp', 'parallel', 'measure']",
    "s3d = dict(get_geom_scene('h_math.u07.line_plane_parallel'))",
    "s5 = dict(get_geom_scene('h_math.u07.cube_3pt_section'))",
    "out = {'euclid': render_geom_scene_html(zs), 'spatial3d': render_geom_scene_html(s3d), 's5_cube': render_geom_scene_html(s5)}",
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
  return JSON.parse(raw) as Record<string, string>;
}

function injectNonce(html: string, nonce: string): string {
  const meta = `<meta name="lucern-kit-nonce" content="${nonce}">`;
  return /<meta\s+name="lucern-kit-nonce"/i.test(html)
    ? html.replace(/(<meta\s+name="lucern-kit-nonce"\s+content=")[^"]*(")/i, `$1${nonce}$2`)
    : html.replace(/<head>/i, `<head>${meta}`);
}

async function mountSandboxedHost(page: Page, srcDoc: string, nonce: string) {
  const errors: string[] = [];
  page.removeAllListeners("console");
  page.removeAllListeners("pageerror");
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
  });
  page.on("pageerror", (err) => errors.push(`pageerror: ${err.message}`));

  await page.setContent(
    `<!DOCTYPE html><html><body style="margin:0;padding:16px;background:#f7f5f0">
      <iframe id="kit" sandbox="allow-scripts" style="width:720px;height:620px;border:0"></iframe>
      <script>
        window.__msgs = [];
        window.__loads = 0;
        window.addEventListener("message", (e) => {
          const f = document.getElementById("kit");
          if (e.source === f.contentWindow && e.data && e.data.nonce === ${JSON.stringify(nonce)}) {
            window.__msgs.push(e.data);
          }
        });
        const f = document.getElementById("kit");
        f.addEventListener("load", () => { window.__loads += 1; });
      </script>
    </body></html>`,
    { waitUntil: "load" },
  );

  await page.evaluate((doc) => {
    const f = document.getElementById("kit") as HTMLIFrameElement;
    f.srcdoc = doc;
  }, injectNonce(srcDoc, nonce));

  await page.waitForFunction(
    () => (window as unknown as { __msgs: Array<{ type: string }> }).__msgs.some((m) => m.type === "lk:ready"),
    undefined,
    { timeout: 10000 },
  );
  return { errors };
}

test.describe("G5 Byrne choreography, postMessage v2, export-svg, and 5-key sandbox visual audit", () => {
  let docs: Record<string, string> = {};

  test.beforeAll(() => {
    docs = renderG5AuditDocs();
  });

  test("euclid2d 5-key sandbox, 4-frame keyframe progression, Byrne highlight/hover, and lk:export-svg", async ({ page }) => {
    await page.setViewportSize({ width: 960, height: 820 });
    const nonce = "audit-v2-euclid";
    const { errors } = await mountSandboxedHost(page, docs.euclid, nonce);
    const frame = page.frameLocator("#kit");

    // 1. Verify sandbox bar buttons (>= 44x44px, 0 emoji) and draw perp + measure + undo + clear
    const toolCheck = await frame.locator('[data-sandbox-bar="1"] button[data-tool]').evaluateAll((btns) =>
      btns.map((b) => {
        const r = b.getBoundingClientRect();
        return {
          tool: b.getAttribute("data-tool"),
          w: r.width,
          h: r.height,
          text: (b.textContent || "").trim(),
        };
      }),
    );
    expect(toolCheck.length).toBeGreaterThanOrEqual(7);
    for (const b of toolCheck) {
      expect(b.w).toBeGreaterThanOrEqual(43.5);
      expect(b.h).toBeGreaterThanOrEqual(43.5);
      expect(b.text).not.toMatch(/[\u{1F300}-\u{1FAFF}]/u);
    }

    const svgLoc = frame.locator("svg.ve-svg");
    const freshSvgBox = async () => {
      await svgLoc.scrollIntoViewIfNeeded();
      const b = (await svgLoc.boundingBox())!;
      expect(b.width).toBeGreaterThan(200);
      return b;
    };

    // Assert S1 OUT_SQ ([data-ref="hyp_c"]) has fill="none" and T0..T3 / MID_SQ have 0 < fill-opacity < 0.5
    const outSqFill = await frame.locator('svg.ve-svg [data-ref="hyp_c"]').first().getAttribute("fill");
    expect(outSqFill).toBe("none");
    for (const ref of ["leg_a", "leg_b", "inner_sq"]) {
      const fos = await frame.locator(`svg.ve-svg [data-ref="${ref}"]`).evaluateAll((els) =>
        els.map((el) => parseFloat(el.getAttribute("fill-opacity") || "0")),
      );
      expect(fos.length).toBeGreaterThanOrEqual(1);
      for (const fo of fos) {
        expect(fo).toBeGreaterThan(0);
        expect(fo).toBeLessThan(0.5);
      }
    }

    await frame.locator('[data-sandbox-bar="1"] button[data-tool="perp"]').click();
    let svgBox = await freshSvgBox();
    await page.mouse.click(svgBox.x + svgBox.width * 0.34, svgBox.y + svgBox.height * 0.15);
    await page.mouse.click(svgBox.x + svgBox.width * 0.20, svgBox.y + svgBox.height * 0.88);
    await page.mouse.click(svgBox.x + svgBox.width * 0.80, svgBox.y + svgBox.height * 0.88);
    await expect(frame.locator("svg.ve-svg g.lk-sb-layer path")).toHaveCount(1);
    await expect(frame.locator('svg.ve-svg g.lk-sb-layer circle[r="5.0"][fill="none"]')).toHaveCount(0);

    await frame.locator('[data-sandbox-bar="1"] button[data-tool="measure"]').click();
    svgBox = await freshSvgBox();
    await page.mouse.click(svgBox.x + svgBox.width * 0.15, svgBox.y + svgBox.height * 0.15);
    await page.mouse.click(svgBox.x + svgBox.width * 0.85, svgBox.y + svgBox.height * 0.15);
    await expect(frame.locator('svg.ve-svg g.lk-sb-layer [data-sb-measure="dist"]')).toHaveCount(1);
    await expect(frame.locator('svg.ve-svg g.lk-sb-layer circle[r="5.0"][fill="none"]')).toHaveCount(0);

    // Unfinished perp pick is cleared immediately on tool switch to select
    await frame.locator('[data-sandbox-bar="1"] button[data-tool="perp"]').click();
    svgBox = await freshSvgBox();
    await page.mouse.click(svgBox.x + svgBox.width * 0.35, svgBox.y + svgBox.height * 0.25);
    await expect(frame.locator('svg.ve-svg g.lk-sb-layer circle[r="5.0"][fill="none"]')).toHaveCount(1);
    await frame.locator('[data-sandbox-bar="1"] button[data-tool="select"]').click();
    await expect(frame.locator('svg.ve-svg g.lk-sb-layer circle[r="5.0"][fill="none"]')).toHaveCount(0);

    await frame.locator('[data-sandbox-bar="1"] button[data-tool="undo"]').click();
    await expect(frame.locator('svg.ve-svg g.lk-sb-layer [data-sb-measure="dist"]')).toHaveCount(0);
    await frame.locator('[data-sandbox-bar="1"] button[data-tool="clear"]').click();
    await expect(frame.locator("svg.ve-svg g.lk-sb-layer > *")).toHaveCount(0);

    // 2. Byrne highlight + 4-frame keyframe choreography with 0 iframe reloads
    const loadsBefore = await page.evaluate(() => (window as unknown as { __loads: number }).__loads);
    for (const kf of [
      { frame_index: 1, reveal_aux_up_to: 0, values: { a: 3, b: 4 }, highlight_refs: [] },
      { frame_index: 2, reveal_aux_up_to: 1, highlight_refs: ["leg_a", "leg_b"] },
      { frame_index: 3, reveal_aux_up_to: 2, highlight_refs: ["hyp_c"] },
      { frame_index: 4, reveal_aux_up_to: 2, highlight_refs: [] },
    ]) {
      await page.evaluate(
        ({ k, n }) => {
          const f = document.getElementById("kit") as HTMLIFrameElement;
          f.contentWindow!.postMessage({ v: 2, type: "lk:keyframe", ...k, nonce: n }, "*");
        },
        { k: kf, n: nonce },
      );
      await page.waitForTimeout(40);
    }
    const loadsAfter = await page.evaluate(() => (window as unknown as { __loads: number }).__loads);
    expect(loadsAfter).toBe(loadsBefore);

    // Trigger lk:highlight and verify stroke-width 1.45x + 0.38 dimming + lk:hover roundtrip
    const firstRef = await frame.locator("svg.ve-svg [data-ref]").first().getAttribute("data-ref");
    if (firstRef) {
      const baseSw = parseFloat((await frame.locator(`svg.ve-svg [data-ref="${firstRef}"]`).first().getAttribute("stroke-width")) || "2");
      await page.evaluate(
        ({ r, n }) => {
          const f = document.getElementById("kit") as HTMLIFrameElement;
          f.contentWindow!.postMessage({ v: 2, type: "lk:highlight", refs: [r], nonce: n }, "*");
        },
        { r: firstRef, n: nonce },
      );
      await page.waitForTimeout(40);
      const litSw = parseFloat((await frame.locator(`svg.ve-svg [data-ref="${firstRef}"]`).first().getAttribute("stroke-width")) || "0");
      expect(litSw).toBeCloseTo(baseSw > 0 ? baseSw * 1.45 : 2.9, 1);

      await frame.locator(`svg.ve-svg [data-ref="${firstRef}"]`).first().dispatchEvent("pointerenter");
      await page.waitForFunction(
        (r) => (window as unknown as { __msgs: Array<{ type: string; refs?: string[] | null }> }).__msgs.some((m) => m.type === "lk:hover" && Array.isArray(m.refs) && m.refs.includes(r)),
        firstRef,
      );
    }

    // 3. Export standalone SVG in light and dark theme
    for (const theme of ["light", "dark"] as const) {
      const reqId = `exp-${theme}`;
      await page.evaluate(
        ({ id, th, n }) => {
          const f = document.getElementById("kit") as HTMLIFrameElement;
          f.contentWindow!.postMessage({ v: 2, type: "lk:export-svg", request_id: id, resolved_theme: th, nonce: n }, "*");
        },
        { id: reqId, th: theme, n: nonce },
      );
      await page.waitForFunction(
        (id) => (window as unknown as { __msgs: Array<{ type: string; request_id?: string }> }).__msgs.some((m) => m.type === "lk:svg-snapshot" && m.request_id === id),
        reqId,
      );
      const svgSnap = await page.evaluate(
        (id) => (window as unknown as { __msgs: Array<{ type: string; request_id?: string; svg?: string }> }).__msgs.find((m) => m.type === "lk:svg-snapshot" && m.request_id === id)?.svg || "",
        reqId,
      );
      expect(svgSnap).not.toContain("var(--");
      expect(svgSnap).not.toContain("<script");
      expect(svgSnap).not.toMatch(/feTurbulence/i);
      expect(svgSnap).not.toContain("$");
      expect(Buffer.byteLength(svgSnap, "utf8")).toBeLessThanOrEqual(65536);
    }

    expect(errors).toEqual([]);
  });

  test("spatial3d lk:keyframe camera transition updates rendered geometry without NaN or errors", async ({ page }) => {
    await page.setViewportSize({ width: 960, height: 820 });
    const nonce = "audit-v2-spatial3d";
    const { errors } = await mountSandboxedHost(page, docs.spatial3d, nonce);
    const frame = page.frameLocator("#kit");

    const beforePts = await frame.locator("svg.ve-svg g.lk3d-faces polygon").first().getAttribute("points");
    await page.evaluate((n) => {
      const f = document.getElementById("kit") as HTMLIFrameElement;
      f.contentWindow!.postMessage(
        { v: 2, type: "lk:keyframe", frame_index: 2, values: { t: 0.25 }, camera: { yaw_deg: 68, pitch_deg: 36 }, nonce: n },
        "*",
      );
    }, nonce);
    await page.waitForTimeout(80);
    const afterPts = await frame.locator("svg.ve-svg g.lk3d-faces polygon").first().getAttribute("points");
    expect(afterPts).not.toBe(beforePts);

    const textBlob = (await frame.locator("svg.ve-svg").textContent()) || "";
    expect(textBlob).not.toMatch(/\bNaN\b|Infinity|\$/);
    expect(errors).toEqual([]);
  });

  test("S5 cube_3pt_section stays under 64 KiB and hydrates P/Q/R concentric terracotta drag rings", async ({ page }) => {
    expect(Buffer.byteLength(docs.s5_cube, "utf8")).toBeLessThan(65536);
    await page.setViewportSize({ width: 960, height: 820 });
    const nonce = "audit-v2-s5-cube";
    const { errors } = await mountSandboxedHost(page, docs.s5_cube, nonce);
    const frame = page.frameLocator("#kit");

    for (const nodeId of ["P", "Q", "R"]) {
      const hit = frame.locator(`svg.ve-svg g.lk3d-pts circle[data-drag-node="${nodeId}"]`);
      await expect(hit).toHaveCount(1);
      const cx = await hit.getAttribute("cx");
      const cy = await hit.getAttribute("cy");
      const outer = frame.locator(`svg.ve-svg g.lk3d-pts circle[cx="${cx}"][cy="${cy}"][r="8.0"]`);
      const inner = frame.locator(`svg.ve-svg g.lk3d-pts circle[cx="${cx}"][cy="${cy}"][r="4.5"]`);
      await expect(outer).toHaveCount(1);
      await expect(inner).toHaveCount(1);
      expect(await outer.getAttribute("stroke")).toBe("var(--accent)");
      expect(await inner.getAttribute("stroke")).toBe("var(--accent)");
    }

    expect(errors).toEqual([]);
  });
});
