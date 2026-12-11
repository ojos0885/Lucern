import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const RUNTIME_DIR = path.resolve(__dirname, "../../../deeptutor/learning/atlas/kit_v2/runtime");
const SPATIAL3D_TS_PATH = path.resolve(__dirname, "../../kit-runtime/spatial3d.ts");
const SPATIAL3D_BUNDLE_PATH = path.join(RUNTIME_DIR, "spatial3d.bundle.js");

function makeS5Scene() {
  return {
    schema_version: "lucern.geom.v1",
    scene_id: "h_math.u07.cube_3pt_section",
    engine: "spatial3d",
    register: "paper",
    title_zh: "正方体三点动态截面与 3~6 边形判定",
    viewport: {
      width: 640,
      height: 420,
      padding_px: 28,
      projection: "oblique_cavalier",
      camera: { yaw_deg: 35, pitch_deg: 25 },
    },
    params: [
      {
        name: "eP",
        label_zh: "P棱",
        kind: "enum",
        initial: "AB",
        options: [
          { value: "AB", label_zh: "AB" },
          { value: "AA1", label_zh: "AA1" },
          { value: "BC", label_zh: "BC" },
        ],
      },
      { name: "t_A", label_zh: "tA", kind: "float", min: 0, max: 1, step: 0.05, initial: 0.5, snap_targets: [0, 0.5, 1] },
      {
        name: "eQ",
        label_zh: "Q棱",
        kind: "enum",
        initial: "AD",
        options: [
          { value: "AD", label_zh: "AD" },
          { value: "DD1", label_zh: "DD1" },
          { value: "CD", label_zh: "CD" },
        ],
      },
      { name: "t_B", label_zh: "tB", kind: "float", min: 0, max: 1, step: 0.05, initial: 0.5, snap_targets: [0, 0.5, 1] },
      {
        name: "eR",
        label_zh: "R棱",
        kind: "enum",
        initial: "AA1",
        options: [
          { value: "AA1", label_zh: "AA1" },
          { value: "BB1", label_zh: "BB1" },
          { value: "A1B1", label_zh: "A1B1" },
        ],
      },
      { name: "t_C", label_zh: "tC", kind: "float", min: 0, max: 1, step: 0.05, initial: 0.5, snap_targets: [0, 0.5, 1] },
    ],
    nodes: [
      { id: "cube", op: "polyhedron", preset: "cube", size: 4, hlr_dashed: true, label_vertices: true, tone: "ink" },
      { id: "P", op: "point3_on_edge", mesh: "cube", edge_param: "eP", t_param: "t_A", label: "P", tone: "accent", draggable: true },
      { id: "Q", op: "point3_on_edge", mesh: "cube", edge_param: "eQ", t_param: "t_B", label: "Q", tone: "accent", draggable: true },
      { id: "R", op: "point3_on_edge", mesh: "cube", edge_param: "eR", t_param: "t_C", label: "R", tone: "accent", draggable: true },
      { id: "pl", op: "plane_3pt", a: "P", b: "Q", c: "R", hidden: true },
      { id: "sec", op: "section_poly", mesh: "cube", plane: "pl", hlr_split: true, tone: "info", fill_alpha: 0.24 },
      { id: "m_nv", op: "measure_poly3", poly: "sec", prop: "nv", hidden: true },
      { id: "m_area", op: "measure_poly3", poly: "sec", prop: "area", hidden: true },
      { id: "m_perim", op: "measure_poly3", poly: "sec", prop: "perim", hidden: true },
    ],
    auxiliary_steps: [
      { step_index: 1, node_ids: ["P", "Q", "R"], reason_zh: "先定棱上三点 P, Q, R" },
      { step_index: 2, node_ids: ["sec"], reason_zh: "再求截平面与正方体交线" },
    ],
    readouts: [
      { id: "ro_nv", label_zh: "截面边数", expr: "m_nv", precision: 0, skip_if_undefined: ["sec"], fallback_zh: "未定义" },
      { id: "ro_area", label_zh: "截面面积", expr: "m_area", precision: 4, skip_if_undefined: ["sec"], fallback_zh: "未定义" },
      { id: "ro_perim", label_zh: "截面周长", expr: "m_perim", precision: 4, skip_if_undefined: ["sec"], fallback_zh: "未定义" },
    ],
    presets: [
      { id: "tri", label_zh: "三角形截面", values: { eP: "AB", t_A: 0.5, eQ: "AD", t_B: 0.5, eR: "AA1", t_C: 0.5 }, note_zh: "正三角形截面" },
      { id: "quad", label_zh: "矩形截面", values: { eP: "AA1", t_A: 0, eQ: "DD1", t_B: 0, eR: "BB1", t_C: 1 }, note_zh: "矩形截面" },
      { id: "pent", label_zh: "五边形截面", values: { eP: "BC", t_A: 0.5, eQ: "CD", t_B: 0.5, eR: "AA1", t_C: 0.5 }, note_zh: "五边形截面" },
      { id: "hex", label_zh: "正六边形截面", values: { eP: "BC", t_A: 0.5, eQ: "DD1", t_B: 0.5, eR: "A1B1", t_C: 0.5 }, note_zh: "正六边形截面" },
    ],
    challenge: {
      prompt_zh: "构造六边形截面 (n=6)",
      lhs_expr: "m_nv",
      op: "eq",
      rhs_expr: "6",
      tol: 1e-6,
      hint_zh: "尝试让三点落在不同对面棱中点",
      success_zh: "已截出正六边形截面！",
      mutates_mastery: false,
    },
  };
}

function buildSsrControlsHtml(scene: Record<string, unknown>): string {
  const params = (scene.params as Array<Record<string, unknown>>) || [];
  const readouts = (scene.readouts as Array<Record<string, unknown>>) || [];
  const presets = (scene.presets as Array<Record<string, unknown>>) || [];
  const aux = (scene.auxiliary_steps as Array<Record<string, unknown>>) || [];
  const challenge = scene.challenge as Record<string, unknown> | undefined;

  const ctrlParts: string[] = [];
  for (const p of params) {
    if (p.kind === "float" || p.kind === "int") {
      ctrlParts.push(
        `<label><span>${p.label_zh}:</span><strong>${p.initial}</strong>` +
          `<input class="lk-slider" type="range" data-param="${p.name}" min="${p.min ?? 0}" max="${p.max ?? 1}" step="${p.step ?? 0.05}" value="${p.initial}"></label>`,
      );
    } else if (p.kind === "enum") {
      const btns = ((p.options as Array<{ value: string; label_zh: string }>) || [])
        .map((o) => `<button type="button" data-val="${o.value}" aria-pressed="${o.value === p.initial}">${o.label_zh}</button>`)
        .join("");
      ctrlParts.push(`<div class="lk-seg" role="radiogroup" data-param="${p.name}">${btns}</div>`);
    } else if (p.kind === "bool") {
      ctrlParts.push(`<button type="button" class="lk-pill" data-param="${p.name}" aria-pressed="${Boolean(p.initial)}">${p.label_zh}</button>`);
    }
  }
  ctrlParts.push('<button type="button" class="lk-pill" data-go="reset">重置</button>');

  const viewPresets = [
    ["cavalier", "斜二测", "true"],
    ["front", "主视", "false"],
    ["top", "俯视", "false"],
    ["left", "左视", "false"],
    ["persp", "透视/正交", "false"],
  ]
    .map(([id, lbl, pr]) => `<button type="button" data-view-preset="${id}" aria-pressed="${pr}">${lbl}</button>`)
    .join("");

  const presetBtns = presets.length
    ? `<div class="lk-seg" data-pill-group="presets">${presets
        .map((it) => `<button type="button" class="lk-pill" data-val="${it.id}" aria-pressed="false">${it.label_zh}</button>`)
        .join("")}</div>`
    : "";

  const kpiHtml = readouts.length
    ? `<div class="lk-kpi-bar">${readouts
        .map((r) => `<span class="lk-kpi" data-readout-id="${r.id}"><span>${r.label_zh}:</span><b>—</b></span>`)
        .join("")}</div>`
    : "";

  const auxHtml = aux.length
    ? `<div class="ctrl-bar" data-aux-stepper="1">` +
      `<button type="button" class="lk-pill" data-aux="prev">上一步</button>` +
      `<button type="button" class="lk-pill" data-aux="next">下一步</button>` +
      `<span class="kit-sub" data-aux="count">${aux.length}/${aux.length}</span>` +
      `<span class="kit-sub" data-aux="reason"></span></div>`
    : "";

  const chHtml = challenge
    ? `<div class="ctrl-bar lk-challenge" data-challenge-box="1" data-mutates-mastery="false">` +
      `<button type="button" class="lk-pill" data-ch="verify">验证</button>` +
      `<button type="button" class="lk-pill" data-ch="hint">提示</button>` +
      `<span data-ch="status"></span></div>`
    : "";

  return [
    '<main class="kit-card">',
    '<div id="lucern-geom-root" data-lucern-geom-root="1">',
    '<figure class="ve-steps" data-start="1">',
    '<div data-lk-stage="1"><svg class="ve-svg" viewBox="0 0 640 420"></svg></div>',
    '<div class="lk-bridge" data-lk-note="1" hidden></div>',
    kpiHtml,
    `<div class="ctrl-bar" data-ctrl-bar="1">${ctrlParts.join("")}</div>`,
    `<div class="lk-seg" role="group" data-view-presets="1">${viewPresets}</div>`,
    presetBtns,
    auxHtml,
    chHtml,
    "</figure>",
    "</div>",
    "</main>",
    `<script id="lucern-geom-scene" type="application/json">${JSON.stringify({ scene, overrides: {}, lang: "zh" })}</script>`,
  ].join("");
}

function mountSpatialBundle(scene: Record<string, unknown>) {
  const bundleJs = fs.readFileSync(SPATIAL3D_BUNDLE_PATH, "utf8");
  document.documentElement.setAttribute("data-kit-id", String(scene.scene_id || "test-3d"));
  document.documentElement.removeAttribute("data-theme");
  document.body.innerHTML = buildSsrControlsHtml(scene);

  new Function(bundleJs)();

  const root = document.getElementById("lucern-geom-root")!;
  const svg = root.querySelector<SVGSVGElement>("svg.ve-svg")!;
  Object.defineProperty(svg, "getBoundingClientRect", {
    configurable: true,
    value: () => ({ left: 0, top: 0, width: 640, height: 420, right: 640, bottom: 420, x: 0, y: 0, toJSON() {} }),
  });
  return { root, svg };
}

function dispatchPtr(target: EventTarget, type: string, clientX: number, clientY: number) {
  const ev = new MouseEvent(type, { bubbles: true, cancelable: true, clientX, clientY, button: 0 });
  Object.defineProperty(ev, "pointerId", { value: 1 });
  target.dispatchEvent(ev);
}

describe("Batch G4: spatial3d.ts & spatial3d.bundle.js runtime", () => {
  let postedMessages: Array<Record<string, unknown>> = [];

  beforeEach(() => {
    postedMessages = [];
    vi.spyOn(window, "parent", "get").mockReturnValue({
      postMessage: (msg: Record<string, unknown>) => {
        postedMessages.push(msg);
      },
    } as unknown as Window);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
    delete (window as unknown as Record<string, unknown>).LucernSpatial3D;
  });

  it("enforces zero Three.js, zero mountGeom2D import, clean bundle hygiene & LucernSpatial3D boot", () => {
    const tsSrc = fs.readFileSync(SPATIAL3D_TS_PATH, "utf8");
    expect(tsSrc).not.toMatch(/\bthree\b/i);
    for (const forbidden of ["mountGeom2D", "solveSingleNode", "renderBasicShapeNode", "renderGridAndAxes", "renderMarksSvg"]) {
      expect(tsSrc).not.toContain(forbidden);
    }
    expect(tsSrc).toContain('autoBootGeom("spatial3d", mountSpatial3D)');
    expect(tsSrc).toContain("LucernSpatial3D");

    const bundleJs = fs.readFileSync(SPATIAL3D_BUNDLE_PATH, "utf8");
    expect(bundleJs).not.toMatch(/\bthree\b/i);
    expect(bundleJs).not.toMatch(/\beval\s*\(|\bnew\s+Function\b|feTurbulence|\$/i);
  });

  it("computes S5 tri/quad/pent/hex presets accurately and handles collinear degeneracy with 0 NaN", () => {
    const s5 = makeS5Scene();
    const { root } = mountSpatialBundle(s5);
    const getKpi = (id: string) => root.querySelector(`[data-readout-id="${id}"] b`)?.textContent?.trim() ?? "";

    // Initial tri preset
    expect(getKpi("ro_nv")).toBe("3");
    expect(parseFloat(getKpi("ro_area"))).toBeCloseTo(2 * Math.sqrt(3), 3);
    expect(parseFloat(getKpi("ro_perim"))).toBeCloseTo(6 * Math.sqrt(2), 3);

    // Quad preset
    root.querySelector<HTMLButtonElement>('[data-pill-group="presets"] button[data-val="quad"]')!.click();
    expect(getKpi("ro_nv")).toBe("4");
    expect(parseFloat(getKpi("ro_area"))).toBeCloseTo(16 * Math.sqrt(2), 3);
    expect(parseFloat(getKpi("ro_perim"))).toBeCloseTo(8 * (1 + Math.sqrt(2)), 3);

    // Pent preset
    root.querySelector<HTMLButtonElement>('[data-pill-group="presets"] button[data-val="pent"]')!.click();
    expect(getKpi("ro_nv")).toBe("5");
    expect(parseFloat(getKpi("ro_area"))).toBeCloseTo((14 * Math.sqrt(11)) / 3, 3);
    expect(parseFloat(getKpi("ro_perim"))).toBeCloseTo(2 * Math.sqrt(2) + 4 * Math.sqrt(10), 3);

    // Hex preset
    root.querySelector<HTMLButtonElement>('[data-pill-group="presets"] button[data-val="hex"]')!.click();
    expect(getKpi("ro_nv")).toBe("6");
    expect(parseFloat(getKpi("ro_area"))).toBeCloseTo(12 * Math.sqrt(3), 3);
    expect(parseFloat(getKpi("ro_perim"))).toBeCloseTo(12 * Math.sqrt(2), 3);

    // Collinear degenerate plane: P=Q=R=(0,0,0) -> "未定义", 0 NaN
    root.querySelector<HTMLButtonElement>('[data-param="eP"] button[data-val="AB"]')!.click();
    root.querySelector<HTMLButtonElement>('[data-param="eQ"] button[data-val="AD"]')!.click();
    root.querySelector<HTMLButtonElement>('[data-param="eR"] button[data-val="AA1"]')!.click();
    for (const pName of ["t_A", "t_B", "t_C"]) {
      const sl = root.querySelector<HTMLInputElement>(`input[data-param="${pName}"]`)!;
      sl.value = "0";
      sl.dispatchEvent(new Event("input", { bubbles: true }));
    }
    expect(getKpi("ro_nv")).toBe("未定义");
    expect(getKpi("ro_area")).toBe("未定义");
    expect(getKpi("ro_perim")).toBe("未定义");
    expect(root.innerHTML).not.toMatch(/\bNaN\b/);
  });

  it("renders two-tier HLR (3 dashed back edges + 9 solid front edges in cavalier, Tier 2 diagonal split)", () => {
    const hlrScene = {
      schema_version: "lucern.geom.v1",
      scene_id: "test.hlr_cube_diag",
      engine: "spatial3d",
      title_zh: "正方体消隐与体对角线遮挡",
      viewport: { width: 640, height: 420, padding_px: 28, projection: "oblique_cavalier" },
      params: [],
      nodes: [
        { id: "cube", op: "polyhedron", preset: "cube", size: 4, hlr_dashed: true, label_vertices: true },
        { id: "pA", op: "point3_free", x: 0, y: 0, z: 0, hidden: true },
        { id: "pC1", op: "point3_free", x: 4, y: 4, z: 4, hidden: true },
        { id: "diag", op: "segment3", a: "pA", b: "pC1", tone: "accent" },
      ],
    };
    const { svg } = mountSpatialBundle(hlrScene);
    const backLines = svg.querySelectorAll("g.lk3d-back line");
    const frontLines = svg.querySelectorAll("g.lk3d-front line");
    // 3 dashed back edges of cube + hidden diagonal inside cube
    expect(backLines.length).toBeGreaterThanOrEqual(4);
    for (const ln of backLines) {
      expect(ln.getAttribute("stroke-dasharray")).toBe("5 4");
    }
    expect(frontLines.length).toBe(9);
  });

  it("renders unfold_net + show_geodesic, sphere, cylinder_cone, surface_3d, helix3, vector3, nacl_cell & vsepr_ch4", () => {
    // 1. Unfold net + geodesic
    const unfoldScene = {
      schema_version: "lucern.geom.v1",
      scene_id: "test.unfold_geo",
      engine: "spatial3d",
      title_zh: "正方体展开图测地线",
      viewport: { width: 640, height: 420, padding_px: 28, projection: "oblique_cavalier" },
      params: [{ name: "fold", label_zh: "展开", kind: "float", min: 0, max: 1, step: 0.05, initial: 1 }],
      nodes: [
        { id: "cube", op: "polyhedron", preset: "cube", size: 4 },
        { id: "net", op: "unfold_net", mesh: "cube", fold_param: "fold", show_geodesic: true },
        { id: "m_geo", op: "measure_poly3", poly: "cube", prop: "volume", hidden: true },
      ],
      readouts: [{ id: "ro_geo", label_zh: "最短路径", expr: "net", precision: 4 }],
    };
    const ufMount = mountSpatialBundle(unfoldScene);
    expect(ufMount.svg.querySelectorAll("g.lk3d-faces polygon")).toHaveLength(6);
    expect(ufMount.svg.querySelectorAll("g.lk3d-front path").length).toBeGreaterThanOrEqual(1);
    expect(parseFloat(ufMount.root.querySelector('[data-readout-id="ro_geo"] b')!.textContent!)).toBeCloseTo(4 * Math.sqrt(5), 3);

    // 2. Cross-subject primitives (sphere, cylinder_cone, surface_3d with contours, helix3, vector3)
    const primScene = {
      schema_version: "lucern.geom.v1",
      scene_id: "test.prims",
      engine: "spatial3d",
      title_zh: "跨学科三维图元",
      viewport: { width: 640, height: 420, padding_px: 28, projection: "ortho", camera: { yaw_deg: 35, pitch_deg: 25 } },
      params: [],
      nodes: [
        { id: "O", op: "point3_free", x: 0, y: 0, z: 0 },
        { id: "P", op: "point3_free", x: 2, y: 1, z: 2 },
        { id: "sph", op: "sphere", center: "O", radius_expr: "1.5", wireframe_rings: 3 },
        { id: "cyl", op: "cylinder_cone", kind: "cone", base_center: "O", radius_expr: "1.5", height_expr: "2.5" },
        { id: "vec", op: "vector3", origin: "O", tip: "P" },
        { id: "hlx", op: "helix3", r_expr: "1.2", pitch_expr: "1.5", turns_expr: "2" },
        { id: "surf", op: "surface_3d", z_expr: "0.2*(x^2 - y^2)", x_range: [-2, 2], y_range: [-2, 2], grid: 10, project_contours: true },
      ],
    };
    const prMount = mountSpatialBundle(primScene);
    expect(prMount.svg.querySelectorAll("g.lk3d-faces polygon")).toHaveLength(100);
    expect(prMount.svg.querySelectorAll("g.lk3d-back line").length).toBeGreaterThan(0);
    expect(prMount.svg.querySelectorAll("g.lk3d-front circle").length).toBeGreaterThanOrEqual(1);
    expect(prMount.svg.querySelectorAll("g.lk3d-front path").length).toBeGreaterThanOrEqual(1);

    // 3. Crystal nacl_cell (27 atoms) & VSEPR CH4 (5 atoms)
    const naclMount = mountSpatialBundle({
      schema_version: "lucern.geom.v1",
      scene_id: "test.nacl",
      engine: "spatial3d",
      title_zh: "NaCl晶胞",
      viewport: { width: 640, height: 420, padding_px: 28, projection: "oblique_cavalier" },
      params: [],
      nodes: [{ id: "cell", op: "polyhedron", preset: "nacl_cell", size: 4 }],
    });
    expect(naclMount.svg.querySelectorAll("g.lk3d-atoms circle")).toHaveLength(54); // 27 atoms * 2 (base + highlight)

    const ch4Mount = mountSpatialBundle({
      schema_version: "lucern.geom.v1",
      scene_id: "test.ch4",
      engine: "spatial3d",
      title_zh: "甲烷正四面体",
      viewport: { width: 640, height: 420, padding_px: 28, projection: "oblique_cavalier" },
      params: [],
      nodes: [{ id: "mol", op: "polyhedron", preset: "vsepr_ch4", size: 4 }],
    });
    expect(ch4Mount.svg.querySelectorAll("g.lk3d-atoms circle")).toHaveLength(10); // 5 atoms * 2
    expect(ch4Mount.svg.querySelectorAll("g.lk3d-atoms line")).toHaveLength(4);
  });

  it("handles point3_on_edge drag (>=22px hit, snap_targets, len2<1e-6 NaN guard) and Arcball empty-canvas drag", () => {
    const s5 = makeS5Scene();
    const { root, svg } = mountSpatialBundle(s5);

    const dragHitP = svg.querySelector<SVGCircleElement>('[data-drag-node="P"]')!;
    expect(dragHitP).not.toBeNull();
    expect(parseFloat(dragHitP.getAttribute("r") || "0")).toBeGreaterThanOrEqual(22);

    const px0 = parseFloat(dragHitP.getAttribute("cx")!);
    const py0 = parseFloat(dragHitP.getAttribute("cy")!);

    // Drag P along projected AB edge in cavalier view (AB goes along -x => (-delta, -delta) in screen px)
    dispatchPtr(dragHitP, "pointerdown", px0, py0);
    dispatchPtr(svg, "pointermove", px0 - 60, py0 + 60);
    dispatchPtr(svg, "pointerup", px0 - 60, py0 + 60);

    const tASlider = root.querySelector<HTMLInputElement>('input[data-param="t_A"]')!;
    const tAAfterDrag = parseFloat(tASlider.value);
    expect(Number.isFinite(tAAfterDrag)).toBe(true);
    expect(tAAfterDrag).not.toBe(0.5);

    // End-on len2 < 1e-6 NaN guard: switch to "top" view where AA1 (vertical edge) projects to a single point!
    root.querySelector<HTMLButtonElement>('button[data-view-preset="top"]')!.click();
    const dragHitR = svg.querySelector<SVGCircleElement>('[data-drag-node="R"]')!;
    const rx0 = parseFloat(dragHitR.getAttribute("cx")!);
    const ry0 = parseFloat(dragHitR.getAttribute("cy")!);
    const tCBefore = root.querySelector<HTMLInputElement>('input[data-param="t_C"]')!.value;

    dispatchPtr(dragHitR, "pointerdown", rx0, ry0);
    dispatchPtr(svg, "pointermove", rx0 + 35, ry0 + 25);
    dispatchPtr(svg, "pointerup", rx0 + 35, ry0 + 25);

    const tCAfter = root.querySelector<HTMLInputElement>('input[data-param="t_C"]')!.value;
    expect(tCAfter).toBe(tCBefore);
    expect(root.innerHTML).not.toMatch(/\bNaN\b/);

    // Reset to cavalier, then perform empty-canvas Arcball drag -> switches oblique_cavalier -> ortho & clears cavalier aria-pressed
    root.querySelector<HTMLButtonElement>('button[data-go="reset"]')!.click();
    const cavBtn = root.querySelector<HTMLButtonElement>('button[data-view-preset="cavalier"]')!;
    expect(cavBtn.getAttribute("aria-pressed")).toBe("true");

    dispatchPtr(svg, "pointerdown", 200, 180);
    dispatchPtr(svg, "pointermove", 280, 120);
    dispatchPtr(svg, "pointerup", 280, 120);
    expect(cavBtn.getAttribute("aria-pressed")).toBe("false");
    expect(root.innerHTML).not.toMatch(/\bNaN\b/);
  });

  it("synchronizes 5 view-preset pills, aux stepper, challenge, reset, and postMessage height/theme handshake", () => {
    const s5 = makeS5Scene();
    const { root } = mountSpatialBundle(s5);

    const viewIds = ["front", "top", "left", "persp", "cavalier"] as const;
    for (const vid of viewIds) {
      root.querySelector<HTMLButtonElement>(`button[data-view-preset="${vid}"]`)!.click();
      for (const checkId of viewIds) {
        const pressed = root.querySelector<HTMLButtonElement>(`button[data-view-preset="${checkId}"]`)!.getAttribute("aria-pressed");
        expect(pressed).toBe(checkId === vid ? "true" : "false");
      }
    }

    // Aux stepper
    const auxCount = root.querySelector('[data-aux="count"]')!;
    expect(auxCount.textContent).toBe("2/2");
    root.querySelector<HTMLButtonElement>('button[data-aux="prev"]')!.click();
    expect(auxCount.textContent).toBe("1/2");
    root.querySelector<HTMLButtonElement>('button[data-aux="next"]')!.click();
    expect(auxCount.textContent).toBe("2/2");

    // Challenge hint + verify (fail -> pass after hex preset)
    const chStatus = root.querySelector('[data-ch="status"]')!;
    root.querySelector<HTMLButtonElement>('button[data-ch="hint"]')!.click();
    expect(chStatus.textContent).toContain("中点");
    root.querySelector<HTMLButtonElement>('button[data-ch="verify"]')!.click();
    expect(chStatus.textContent).toBe("尚未达成");

    root.querySelector<HTMLButtonElement>('[data-pill-group="presets"] button[data-val="hex"]')!.click();
    root.querySelector<HTMLButtonElement>('button[data-ch="verify"]')!.click();
    expect(chStatus.textContent).toContain("正六边形");

    const chPosts = postedMessages.filter((m) => m.type === "lk:challenge");
    expect(chPosts).toHaveLength(2);
    expect(chPosts[0]?.passed).toBe(false);
    expect(chPosts[1]?.passed).toBe(true);
    expect(chPosts[1]?.mutates_mastery).toBe(false);

    // Height handshake emitted both formats
    expect(postedMessages.some((m) => m.type === "lucern-kit-height" && typeof m.height === "number")).toBe(true);
    expect(postedMessages.some((m) => m.type === "lk:height" && typeof m.height === "number")).toBe(true);

    // Incoming theme message toggles dark mode
    window.dispatchEvent(new MessageEvent("message", { data: { type: "lucern-theme", theme: "dark" } }));
    expect(document.documentElement.dataset.theme).toBe("dark");

    // Reset restores cavalier + initial params
    root.querySelector<HTMLButtonElement>('button[data-go="reset"]')!.click();
    expect(root.querySelector('button[data-view-preset="cavalier"]')?.getAttribute("aria-pressed")).toBe("true");
    expect(root.querySelector('[data-readout-id="ro_nv"] b')?.textContent).toBe("3");
  });
});
