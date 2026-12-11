import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createExprCache,
  createGeomHostChrome,
  type LucernGeomSceneV1,
} from "../../kit-runtime/core";
import LucernAnalytic2D from "../../kit-runtime/analytic2d";
import LucernEuclid2D from "../../kit-runtime/euclid2d";
import LucernSpatial3D from "../../kit-runtime/spatial3d";

const RUNTIME_DIR = path.resolve(__dirname, "../../../deeptutor/learning/atlas/kit_v2/runtime");

function installDomGlobals(nonce = "g5-test-nonce") {
  document.head.innerHTML = `<meta name="lucern-kit-nonce" content="${nonce}">`;
  document.documentElement.dataset.theme = "light";
  const posted: Array<Record<string, unknown>> = [];
  const parentWin = {
    postMessage: (msg: unknown) => {
      posted.push(msg as Record<string, unknown>);
    },
  } as unknown as Window;
  vi.spyOn(window, "parent", "get").mockReturnValue(parentWin);

  const origCreate = document.createElementNS.bind(document);
  vi.spyOn(document, "createElementNS").mockImplementation(((ns: string, tag: string) => {
    const el = origCreate(ns, tag);
    if (tag === "svg") {
      Object.defineProperty(el, "getBoundingClientRect", {
        configurable: true,
        value: () => ({ left: 0, top: 0, width: 640, height: 400, right: 640, bottom: 400 }),
      });
    }
    if (tag === "text") {
      Object.defineProperty(el, "getComputedTextLength", {
        configurable: true,
        value: () => ((el.textContent || "").length || 1) * 7.5,
      });
    }
    return el;
  }) as typeof document.createElementNS);

  return {
    posted,
    parentWin,
    dispatchFromParent: (data: unknown) =>
      window.dispatchEvent(new MessageEvent("message", { data, source: parentWin })),
  };
}

function makeByrneEuclidScene(withSandbox = true): LucernGeomSceneV1 {
  return {
    schema_version: "lucern.geom.v1",
    scene_id: "j_math.u08.t09.s1.zhaoshuang",
    engine: "euclid2d",
    register: "paper",
    title_zh: "赵爽弦图",
    byrne_palette: { leg_a: "accent", leg_b: "info", hyp_c: "ok" },
    viewport: { width: 640, height: 400, bounds: [-1, 7, -1, 5], padding_px: 28 },
    params: [
      { name: "a", label_zh: "a", kind: "float", min: 1, max: 5, step: 0.5, initial: 3 },
      { name: "b", label_zh: "b", kind: "float", min: 1, max: 5, step: 0.5, initial: 4 },
    ],
    nodes: [
      { id: "O", op: "point_free", x: 0, y: 0, label: "O", draggable: true },
      { id: "A", op: "point_expr", x: "a", y: "0", label: "A" },
      { id: "B", op: "point_expr", x: "0", y: "b", label: "B" },
      { id: "seg_a", op: "segment", a: "O", b: "A", tone: "accent", stroke_w: 2, byrne_ref: "leg_a" },
      { id: "seg_b", op: "segment", a: "O", b: "B", tone: "info", stroke_w: 2, byrne_ref: "leg_b" },
      { id: "seg_c", op: "segment", a: "A", b: "B", tone: "ok", stroke_w: 2, byrne_ref: "hyp_c" },
    ],
    auxiliary_steps: [
      { step_index: 1, node_ids: ["seg_b"], reason_zh: "补充直角边 b" },
      { step_index: 2, node_ids: ["seg_c"], reason_zh: "连接斜边 c" },
    ],
    readouts: [
      { id: "ro_a", label_zh: "a", expr: "a", byrne_ref: "leg_a" },
      { id: "ro_c", label_zh: "c", expr: "hypot(a,b)", byrne_ref: "hyp_c" },
    ],
    challenge: {
      prompt_zh: "使斜边等于5",
      lhs_expr: "hypot(a,b)",
      op: "eq",
      rhs_expr: "5",
      tol: 0.05,
      hint_zh: "试3-4-5",
      success_zh: "达成",
      mutates_mastery: false,
    },
    ...(withSandbox ? { sandbox_tools: ["segment", "perp", "parallel", "measure"] as const } : {}),
  } as LucernGeomSceneV1;
}

function buildHostDom(scene: LucernGeomSceneV1): HTMLElement {
  const root = document.createElement("div");
  root.id = "lucern-geom-root";
  root.className = "kit-card";
  const roHtml = (scene.readouts || [])
    .map(
      (r) =>
        `<div class="lk-kpi" data-readout-id="${r.id}"${r.byrne_ref ? ` data-ref="${r.byrne_ref}"` : ""}><span>${r.label_zh}</span><b></b></div>`,
    )
    .join("");
  const auxHtml = scene.auxiliary_steps?.length
    ? `<button type="button" data-aux="prev">-</button><span data-aux="count"></span><span data-aux="reason"></span><button type="button" data-aux="next">+</button>`
    : "";
  const chHtml = scene.challenge
    ? `<button type="button" data-ch="hint">H</button><button type="button" data-ch="verify">V</button><span data-ch="status"></span>`
    : "";
  root.innerHTML = `<div data-lk-stage></div><div data-lk-note hidden></div><div data-ctrl-bar>${auxHtml}${chHtml}<button type="button" data-go="reset">Reset</button></div><div class="readouts">${roHtml}</div>`;
  document.body.innerHTML = "";
  document.body.appendChild(root);
  return root;
}

function svgClick(svg: SVGSVGElement, px: number, py: number) {
  const ev = new Event("pointerdown", { bubbles: true }) as unknown as PointerEvent;
  Object.defineProperties(ev, {
    clientX: { value: px },
    clientY: { value: py },
    button: { value: 0 },
  });
  svg.dispatchEvent(ev);
}

describe("G5 postMessage v2, Byrne highlight/hover, lk:export-svg, and 5-key sandbox", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    document.body.innerHTML = "";
    document.head.innerHTML = "";
    delete document.documentElement.dataset.theme;
    delete document.documentElement.dataset.dtThemeMode;
    vi.restoreAllMocks();
  });

  it("enforces v2 nonce/source/64KiB guards and handles all 11 Host<->Lab messages + v1 compat", () => {
    const { posted, dispatchFromParent } = installDomGlobals("sec-nonce-42");
    const scene = makeByrneEuclidScene(true);
    const root = buildHostDom(scene);
    const inst = LucernEuclid2D.mount(root, scene);

    const ready = posted.find((m) => m.type === "lk:ready");
    expect(ready).toMatchObject({
      v: 2,
      type: "lk:ready",
      engine: "euclid2d",
      nonce: "sec-nonce-42",
    });
    expect(ready?.capabilities).toEqual(["2d", "byrne", "export-svg", "sandbox"]);
    expect(posted.some((m) => m.type === "lk:height" && (m.height as number) >= 260 && (m.height as number) <= 2400)).toBe(true);
    expect(posted.some((m) => m.type === "lucern-kit-height")).toBe(true);

    // Reject wrong nonce, missing v:2 on lk:*, wrong source, and >65536 B payload
    dispatchFromParent({ v: 2, type: "lk:theme", theme: "dark", nonce: "wrong" });
    expect(document.documentElement.dataset.theme).toBe("light");
    dispatchFromParent({ type: "lk:theme", theme: "dark", nonce: "sec-nonce-42" });
    expect(document.documentElement.dataset.theme).toBe("light");
    window.dispatchEvent(
      new MessageEvent("message", {
        data: { v: 2, type: "lk:theme", theme: "dark", nonce: "sec-nonce-42" },
        source: window,
      }),
    );
    expect(document.documentElement.dataset.theme).toBe("light");
    dispatchFromParent({
      v: 2,
      type: "lk:set-params",
      values: { a: 4, pad: "x".repeat(70000) },
      nonce: "sec-nonce-42",
    });
    expect(inst.getState().a).toBe(3);

    // Accept v2 lk:theme and v1 compat { type: "theme" } / { type: "lucern-kit-params" }
    dispatchFromParent({ v: 2, type: "lk:theme", theme: "dark", nonce: "sec-nonce-42" });
    expect(document.documentElement.dataset.theme).toBe("dark");
    dispatchFromParent({ type: "theme", theme: "light" });
    expect(document.documentElement.dataset.theme).toBe("light");
    dispatchFromParent({ type: "lucern-kit-params", params: { a: 4.5 }, nonce: "sec-nonce-42" });
    expect(inst.getState().a).toBe(4.5);

    // lk:set-params clamps & updates readouts
    dispatchFromParent({ v: 2, type: "lk:set-params", values: { a: 99, b: 4 }, nonce: "sec-nonce-42" });
    expect(inst.getState().a).toBe(5);
    expect(root.querySelector('[data-readout-id="ro_a"] b')?.textContent).toBe("5.00");

    // lk:highlight scales stroke-width by 1.45x, adds .is-lit, dims non-matching to 0.38, and clears
    const segA = root.querySelector<SVGElement>('svg.ve-svg [data-ref="leg_a"]')!;
    const segC = root.querySelector<SVGElement>('svg.ve-svg [data-ref="hyp_c"]')!;
    const pillA = root.querySelector<HTMLElement>('.lk-kpi[data-ref="leg_a"]')!;
    expect(segA.getAttribute("stroke-width")).toBe("2.0");

    dispatchFromParent({ v: 2, type: "lk:highlight", refs: ["leg_a"], nonce: "sec-nonce-42" });
    expect(segA.getAttribute("stroke-width")).toBe("2.90");
    expect(pillA.classList.contains("is-lit")).toBe(true);
    expect(segC.getAttribute("opacity")).toBe("0.38");

    dispatchFromParent({ v: 2, type: "lk:highlight", refs: null, nonce: "sec-nonce-42" });
    expect(segA.getAttribute("stroke-width")).toBe("2.0");
    expect(pillA.classList.contains("is-lit")).toBe(false);
    expect(segC.getAttribute("opacity")).toBeNull();

    // lk:hover emits on pointerenter/focus & null on pointerleave
    segA.dispatchEvent(new Event("pointerenter"));
    expect(posted.at(-1)).toMatchObject({ v: 2, type: "lk:hover", refs: ["leg_a"], nonce: "sec-nonce-42" });
    segA.dispatchEvent(new Event("pointerleave"));
    expect(posted.at(-1)).toMatchObject({ v: 2, type: "lk:hover", refs: null, nonce: "sec-nonce-42" });
    pillA.dispatchEvent(new Event("focus"));
    expect(posted.at(-1)).toMatchObject({ v: 2, type: "lk:hover", refs: ["leg_a"], nonce: "sec-nonce-42" });

    // lk:keyframe updates values, reveal_aux_up_to, and highlight_refs without reloading SVG
    const svgBefore = root.querySelector("svg.ve-svg");
    dispatchFromParent({
      v: 2,
      type: "lk:keyframe",
      frame_index: 2,
      values: { a: 3, b: 4 },
      reveal_aux_up_to: 1,
      highlight_refs: ["leg_b"],
      nonce: "sec-nonce-42",
    });
    expect(root.querySelector("svg.ve-svg")).toBe(svgBefore);
    expect(root.querySelector('[data-aux="count"]')?.textContent).toBe("1/2");
    expect(svgBefore!.querySelector('[data-ref="hyp_c"]')).toBeNull();
    expect(root.querySelector<HTMLElement>('.lk-kpi[data-ref="hyp_c"]')?.style.opacity).toBe("0.38");
    expect(root.querySelector<SVGElement>('[data-ref="leg_b"]')?.getAttribute("stroke-width")).toBe("2.90");

    // lk:lifecycle toggles active state without error
    dispatchFromParent({ v: 2, type: "lk:lifecycle", active: false, nonce: "sec-nonce-42" });
    dispatchFromParent({ v: 2, type: "lk:lifecycle", active: true, nonce: "sec-nonce-42" });

    // lk:challenge sets mutates_mastery: false
    dispatchFromParent({ v: 2, type: "lk:keyframe", frame_index: 4, reveal_aux_up_to: 2, highlight_refs: [], nonce: "sec-nonce-42" });
    root.querySelector<HTMLButtonElement>('button[data-ch="verify"]')!.click();
    const chMsg = posted.find((m) => m.type === "lk:challenge");
    expect(chMsg).toMatchObject({
      v: 2,
      type: "lk:challenge",
      scene_id: scene.scene_id,
      passed: true,
      mutates_mastery: false,
      nonce: "sec-nonce-42",
    });

    // lk:export-svg produces standalone dark & light SVG without var(--, <script, feTurbulence, or raw $
    dispatchFromParent({ v: 2, type: "lk:export-svg", request_id: "req-dark", resolved_theme: "dark", nonce: "sec-nonce-42" });
    const snap = posted.find((m) => m.type === "lk:svg-snapshot" && m.request_id === "req-dark");
    expect(snap).toBeDefined();
    const svgOut = String(snap?.svg || "");
    expect(svgOut).toContain("#201d1a");
    expect(svgOut).toContain("#e0834f");
    expect(svgOut).toContain('paint-order="stroke"');
    expect(svgOut).not.toContain("var(--");
    expect(svgOut).not.toContain("<script");
    expect(svgOut).not.toMatch(/feTurbulence/i);
    expect(svgOut).not.toContain("$");
    expect(Buffer.byteLength(svgOut, "utf8")).toBeLessThanOrEqual(65536);

    inst.destroy();
  });

  it("supports 5-key Euclidean sandbox tools (segment, perp, parallel, measure, undo, clear) without mutating DAG", () => {
    installDomGlobals("sb-nonce");
    const withoutSb = makeByrneEuclidScene(false);
    const rootNoSb = buildHostDom(withoutSb);
    const instNoSb = LucernEuclid2D.mount(rootNoSb, withoutSb);
    expect(rootNoSb.querySelector('[data-sandbox-bar="1"]')).toBeNull();
    expect(rootNoSb.querySelector(".lk-sb-layer")).toBeNull();
    instNoSb.destroy();

    const scene = makeByrneEuclidScene(true);
    const origNodeCount = scene.nodes.length;
    const root = buildHostDom(scene);
    const inst = LucernEuclid2D.mount(root, scene);
    const svg = root.querySelector<SVGSVGElement>("svg.ve-svg")!;
    const toolBtn = (t: string) => root.querySelector<HTMLButtonElement>(`[data-sandbox-bar="1"] button[data-tool="${t}"]`)!;

    expect(toolBtn("select").getAttribute("aria-pressed")).toBe("true");
    expect(toolBtn("undo").disabled).toBe(true);

    const pickRings = () =>
      Array.from(root.querySelectorAll('.lk-sb-layer circle[fill="none"]')).filter(
        (c) => parseFloat(c.getAttribute("r") || "0") === 5,
      );

    // Segment (2 points) -> 0 residual pick rings on completion; 1 pick cleared on reset
    toolBtn("segment").click();
    expect(toolBtn("segment").getAttribute("aria-pressed")).toBe("true");
    svgClick(svg, 120, 320);
    expect(pickRings()).toHaveLength(1);
    svgClick(svg, 360, 120);
    expect(pickRings()).toHaveLength(0);
    expect(root.querySelectorAll(".lk-sb-layer line").length).toBe(1);
    expect(toolBtn("undo").disabled).toBe(false);

    // Perp (3-point click: point + p1 + p2 -> draws perp line + right angle path + anchor dot at p + foot circle at h, 0 pick rings)
    toolBtn("perp").click();
    svgClick(svg, 240, 100);
    expect(pickRings()).toHaveLength(1);
    svgClick(svg, 120, 300);
    svgClick(svg, 480, 300);
    expect(pickRings()).toHaveLength(0);
    expect(root.querySelectorAll(".lk-sb-layer path").length).toBeGreaterThanOrEqual(1);
    expect(root.querySelectorAll('.lk-sb-layer circle[r="3.0"]').length).toBeGreaterThanOrEqual(4);

    // Unfinished perp pick cleared when switching to select
    svgClick(svg, 450, 140);
    expect(pickRings()).toHaveLength(1);
    toolBtn("select").click();
    expect(pickRings()).toHaveLength(0);

    // Parallel (3-point click: point + p1 + p2)
    toolBtn("parallel").click();
    svgClick(svg, 240, 150);
    svgClick(svg, 120, 300);
    svgClick(svg, 480, 300);
    expect(pickRings()).toHaveLength(0);
    expect(root.querySelectorAll(".lk-sb-layer line").length).toBeGreaterThanOrEqual(3);

    // Measure (2-pt dist -> 0 pick rings, undo removes it immediately; re-measure -> 3rd click converts to angle pill)
    toolBtn("measure").click();
    svgClick(svg, 210, 260);
    expect(pickRings()).toHaveLength(1);
    svgClick(svg, 340, 260);
    expect(pickRings()).toHaveLength(0);
    expect(root.querySelector('.lk-sb-layer [data-sb-measure="dist"] text')?.textContent).toContain("d = ");
    toolBtn("undo").click();
    expect(root.querySelector('.lk-sb-layer [data-sb-measure="dist"]')).toBeNull();
    expect(pickRings()).toHaveLength(0);
    svgClick(svg, 210, 260);
    svgClick(svg, 340, 260);
    expect(pickRings()).toHaveLength(0);
    svgClick(svg, 340, 140);
    expect(pickRings()).toHaveLength(0);
    expect(root.querySelector('.lk-sb-layer [data-sb-measure="angle"] text')?.textContent).toContain("°");

    // Unfinished pick cleared on reset
    toolBtn("segment").click();
    svgClick(svg, 180, 180);
    expect(pickRings()).toHaveLength(1);
    root.querySelector<HTMLButtonElement>('button[data-go="reset"]')!.click();
    expect(pickRings()).toHaveLength(0);

    // Undo and Clear leave original scene DAG intact
    const countBeforeUndo = root.querySelectorAll(".lk-sb-layer > *").length;
    toolBtn("undo").click();
    expect(root.querySelectorAll(".lk-sb-layer > *").length).toBeLessThan(countBeforeUndo);
    toolBtn("clear").click();
    expect(root.querySelectorAll(".lk-sb-layer > *")).toHaveLength(0);
    expect(toolBtn("clear").disabled).toBe(true);
    expect(scene.nodes).toHaveLength(origNodeCount);

    inst.destroy();
  });

  it("handles lk:keyframe camera on spatial3d, PNG fallback export on analytic2d, and direct createGeomHostChrome", () => {
    const { posted, dispatchFromParent } = installDomGlobals("multi-nonce");

    // 1) spatial3d lk:keyframe camera
    const s3d: LucernGeomSceneV1 = {
      schema_version: "lucern.geom.v1",
      scene_id: "h_math.u07.line_plane_parallel",
      engine: "spatial3d",
      title_zh: "线面平行",
      viewport: { width: 640, height: 400, camera: { yaw_deg: 35, pitch_deg: 25 } },
      params: [{ name: "t", label_zh: "t", kind: "float", min: 0, max: 1, initial: 0.5 }],
      nodes: [
        { id: "cube", op: "polyhedron", preset: "cube", size: 4, byrne_ref: "base_box" },
        { id: "P", op: "point3_on_edge", mesh: "cube", edge: "AB", t_param: "t", label: "P", byrne_ref: "pt_p" },
      ],
    };
    const root3 = buildHostDom(s3d);
    const i3 = LucernSpatial3D.mount(root3, s3d);
    const polyBefore = root3.querySelector("svg.ve-svg g.lk3d-faces polygon")?.getAttribute("points");
    dispatchFromParent({
      v: 2,
      type: "lk:keyframe",
      frame_index: 2,
      values: { t: 0.25 },
      camera: { yaw_deg: 65, pitch_deg: 40 },
      highlight_refs: ["pt_p"],
      nonce: "multi-nonce",
    });
    const polyAfter = root3.querySelector("svg.ve-svg g.lk3d-faces polygon")?.getAttribute("points");
    expect(polyAfter).not.toBe(polyBefore);
    expect(root3.querySelector<SVGElement>('svg.ve-svg [data-ref="base_box"]')?.getAttribute("opacity")).toBe("0.38");
    i3.destroy();

    // 2) analytic2d export-svg PNG fallback when canvas-backed curve renders
    const origGetCtx = HTMLCanvasElement.prototype.getContext;
    const origToDataUrl = HTMLCanvasElement.prototype.toDataURL;
    HTMLCanvasElement.prototype.getContext = (() => ({
      setTransform: vi.fn(),
      clearRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      fill: vi.fn(),
      stroke: vi.fn(),
      fillRect: vi.fn(),
      drawImage: vi.fn(),
    })) as unknown as typeof HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.toDataURL = (() => "data:image/png;base64,AAAA") as typeof HTMLCanvasElement.prototype.toDataURL;
    try {
      const a2d: LucernGeomSceneV1 = {
        schema_version: "lucern.geom.v1",
        scene_id: "u_calc.riemann",
        engine: "analytic2d",
        title_zh: "积分",
        viewport: { width: 640, height: 400, bounds: [0, 4, 0, 16] },
        params: [{ name: "n", label_zh: "n", kind: "int", min: 2, max: 20, initial: 4 }],
        nodes: [
          { id: "f", op: "fn_explicit", expr: "x^2", byrne_ref: "curve" },
          { id: "rs", op: "riemann_sum", fn_id: "f", a_expr: "0", b_expr: "2", n_param: "n" },
        ],
      };
      const rootA = buildHostDom(a2d);
      const iA = LucernAnalytic2D.mount(rootA, a2d);
      dispatchFromParent({ v: 2, type: "lk:export-svg", request_id: "a2d-png", resolved_theme: "light", nonce: "multi-nonce" });
      const snapA = posted.find((m) => m.type === "lk:svg-snapshot" && m.request_id === "a2d-png");
      expect(String(snapA?.svg || "")).toContain("data:image/png;base64,AAAA");
      iA.destroy();
    } finally {
      HTMLCanvasElement.prototype.getContext = origGetCtx;
      HTMLCanvasElement.prototype.toDataURL = origToDataUrl;
    }

    // 3) createGeomHostChrome direct public usage
    const directRoot = buildHostDom(s3d);
    const svgEl = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const onRender = vi.fn();
    const chr = createGeomHostChrome({
      root: directRoot,
      scene: s3d,
      svg: svgEl,
      engine: "spatial3d",
      capabilities: ["3d", "export-svg"],
      paramValues: { t: 0.5 },
      ec: createExprCache(),
      ev: {},
      onRender,
      onSolve: vi.fn(),
    });
    chr[12]();
    expect(posted.some((m) => m.type === "lk:ready" && m.engine === "spatial3d")).toBe(true);
    chr[15]();
  });

  it("renders S1 OUT_SQ polygon with fill_alpha=0 as fill='none' and T0..T3/MID_SQ with 0 < fill-opacity < 0.5", () => {
    installDomGlobals("s1-poly-nonce");
    const s1Poly: LucernGeomSceneV1 = {
      schema_version: "lucern.geom.v1",
      scene_id: "j_math.u08.t09.s1.zhaoshuang",
      engine: "euclid2d",
      register: "blueprint",
      title_zh: "赵爽弦图与勾股面积恒等式",
      viewport: { width: 640, height: 400, bounds: [-1, 8.2, -1, 8.2], padding_px: 32 },
      params: [
        { name: "a", label_zh: "a", kind: "float", min: 1, max: 4.5, initial: 3 },
        { name: "b", label_zh: "b", kind: "float", min: 1.5, max: 5.5, initial: 4 },
      ],
      nodes: [
        { id: "V0", op: "point_expr", x: "0", y: "0" },
        { id: "V1", op: "point_expr", x: "hypot(a,b)", y: "0" },
        { id: "V2", op: "point_expr", x: "hypot(a,b)", y: "hypot(a,b)" },
        { id: "V3", op: "point_expr", x: "0", y: "hypot(a,b)" },
        { id: "P0", op: "point_expr", x: "b*b/hypot(a,b)", y: "a*b/hypot(a,b)" },
        { id: "P1", op: "point_expr", x: "hypot(a,b)-a*b/hypot(a,b)", y: "b*b/hypot(a,b)" },
        { id: "P2", op: "point_expr", x: "hypot(a,b)-b*b/hypot(a,b)", y: "hypot(a,b)-a*b/hypot(a,b)" },
        { id: "P3", op: "point_expr", x: "a*b/hypot(a,b)", y: "hypot(a,b)-b*b/hypot(a,b)" },
        { id: "T0", op: "polygon", pts: ["V0", "V1", "P0"], tone: "info", fill_alpha: 0.18, byrne_ref: "leg_a" },
        { id: "T1", op: "polygon", pts: ["V1", "V2", "P1"], tone: "ok", fill_alpha: 0.16, byrne_ref: "leg_b" },
        { id: "T2", op: "polygon", pts: ["V2", "V3", "P2"], tone: "info", fill_alpha: 0.18, byrne_ref: "leg_a" },
        { id: "T3", op: "polygon", pts: ["V3", "V0", "P3"], tone: "ok", fill_alpha: 0.16, byrne_ref: "leg_b" },
        { id: "MID_SQ", op: "polygon", pts: ["P0", "P1", "P2", "P3"], tone: "warn", fill_alpha: 0.28, byrne_ref: "inner_sq" },
        { id: "OUT_SQ", op: "polygon", pts: ["V0", "V1", "V2", "V3"], tone: "accent", fill_alpha: 0.0, stroke_w: 2.4, byrne_ref: "hyp_c" },
      ],
    };
    const root = buildHostDom(s1Poly);
    const inst = LucernEuclid2D.mount(root, s1Poly);
    const outSq = root.querySelector<SVGElement>('svg.ve-svg [data-ref="hyp_c"]');
    expect(outSq).not.toBeNull();
    expect(outSq?.getAttribute("fill")).toBe("none");
    for (const ref of ["leg_a", "leg_b", "inner_sq"]) {
      const els = root.querySelectorAll<SVGElement>(`svg.ve-svg [data-ref="${ref}"]`);
      expect(els.length).toBeGreaterThanOrEqual(1);
      els.forEach((el) => {
        const fo = parseFloat(el.getAttribute("fill-opacity") || "0");
        expect(fo).toBeGreaterThan(0);
        expect(fo).toBeLessThan(0.5);
      });
    }
    inst.destroy();
  });

  it("keeps compiled runtime bundles clean of all forbidden redline tokens", () => {
    for (const file of ["euclid2d.bundle.js", "analytic2d.bundle.js", "spatial3d.bundle.js"]) {
      const code = fs.readFileSync(path.join(RUNTIME_DIR, file), "utf8");
      expect(code).not.toMatch(/\$/);
      expect(code).not.toMatch(/https?:\/\//i);
      expect(code).not.toMatch(/\beval\b/);
      expect(code).not.toMatch(/\bnew\s+Function\b/);
      expect(code).not.toMatch(/feTurbulence/i);
      expect(code).not.toMatch(/\bthree\b/i);
      expect(code).not.toMatch(/<select\b/i);
    }
  });
});
