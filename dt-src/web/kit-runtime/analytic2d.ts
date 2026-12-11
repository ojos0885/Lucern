import {
  ab, autoBootGeom, clampNum, clipSegmentToRect, createSvgEl, cs, doc, f1, hasOwn, hy, isArr, mn, mountGeom2D,
  mx, nf, P, PI, renderBasicShapeNode, renderGridAndAxes,
  renderMarksSvg, rnd, sa, setRef, sn, svgCirc, svgLn, svgPath, toneVar, win,
  type Geom2DHandle, type GeomNodeBase, type LucernGeomSceneV1, type MountOptions,
} from "./core";

export type Analytic2DInstance = Geom2DHandle;
const MS_LUT = "  03013112  02323202  12310103  ";
const csS = doc && win?.getComputedStyle?.(doc.documentElement);
const cHex = (t?: string) => csS?.getPropertyValue(toneVar(t).slice(4, -1)).trim() || "#a84b18";

function niceStep(span: number): number {
  const raw = span / 7; if (!nf(raw) || raw <= 0) return 1;
  const mag = 10 ** Math.floor(Math.log10(raw)), n = raw / mag;
  return (n < 1.5 ? 1 : n < 3.5 ? 2 : n < 7.5 ? 5 : 10) * mag;
}

function mountAnalytic2D(container: HTMLElement, scene: LucernGeomSceneV1, opts?: MountOptions): Analytic2DInstance {
  let canvas!: HTMLCanvasElement, cw = 640, ch = 400, cDrawn = false, vwS = 640, vhS = 400;

  return mountGeom2D(container, scene, opts, "analytic2d", false, (svg, segs, lbls, gP, ctx, vt, nds, hid, stl) => {
      const c2d = canvas.getContext?.("2d") ?? null, env = ctx.ev, ec = ctx.ec, vp = scene.viewport;
      vwS = vt.w; vhS = vt.h; cDrawn = false;
      if (c2d) { c2d.setTransform(1, 0, 0, 1, 0, 0); c2d.clearRect(0, 0, cw, ch); c2d.setTransform(cw / vt.w, 0, 0, ch / vt.h, 0, 0); }
      renderGridAndAxes(svg, vt, vp.show_grid !== false, vp.show_axes !== false, !scene.display?.hide_axes_ticks, niceStep, lbls, segs);
      const gC = createSvgEl("g"), gM = createSvgEl("g"), xSp = vt.x1 - vt.x0, ySp = vt.y1 - vt.y0;
      const px = (x: number) => vt.ox + x * vt.sx, py = (y: number) => vt.oy - y * vt.sy, ev = ec.e, lE = { ...env };
      const mv = (x: number, y: number, l?: number) => (l ? c2d!.lineTo(x, y) : c2d!.moveTo(x, y));
      const ln2d = (x0: number, y0: number, x1: number, y1: number) => { mv(x0, y0); mv(x1, y1, 1); };
      const fnMap = new Map<string, GeomNodeBase>();
      for (const n of nds) if (n.op === "fn_explicit") fnMap.set(n.id, n);
      const evalFn = (fnId: unknown, xV: number): number => {
        const nd = fnMap.get(fnId as string), dom = nd && isArr(nd.domain) ? nd.domain : null;
        return !nd || (dom && (xV < +dom[0] || xV > +dom[1])) ? NaN : ev(nd.expr, { ...env, [(nd.var as string) || "x"]: xV });
      };
      const gridEval = (nx: number, ny: number, fn: (e: Record<string, number>) => number, ctr = false) => {
        const v = new Float64Array((nx + 1) * (ny + 1));
        for (let iy = 0; iy < ny + +!ctr; iy++) { lE.y = vt.y0 + (ySp * (iy + +ctr * 0.5)) / ny; for (let ix = 0; ix < nx + +!ctr; ix++) { lE.x = vt.x0 + (xSp * (ix + +ctr * 0.5)) / nx; v[iy * (nx + 1) + ix] = fn(lE); } }
        return v;
      };
      let curCol = "", curSw = 2.2, curNd: GeomNodeBase | null = null;
      const drawC = (pts: Array<[number, number] | null>, dash = false) => {
        let d = "", lX = NaN, lY = NaN;
        for (let i = 0; i < pts.length - 1; i++) {
          const p0 = pts[i], p1 = pts[i + 1], cl = p0 && p1 ? clipSegmentToRect(p0[0], p0[1], p1[0], p1[1], vt.x0, vt.y0, vt.x1, vt.y1) : null;
          if (!cl) { lX = NaN; continue; }
          if (cl[0] !== lX || cl[1] !== lY) d += "M" + P(px(cl[0]), py(cl[1]));
          d += "L" + P(px(cl[2]), py(cl[3])); lX = cl[2]; lY = cl[3];
        }
        if (d) { const el = svgPath(gC, d, curCol, curSw, "none", 0, dash); if (curNd) setRef(el, curNd); }
      };
      const samp = (n: number, f: (u: number) => [number, number] | null, dash = false) => { const pts: Array<[number, number] | null> = []; for (let k = 0; k <= n; k++) pts.push(f(k / n)); drawC(pts, dash); };

      for (const nd of nds) {
        if (nd.hidden || hid(nd.id)) continue;
        curNd = nd;
        const tone = nd.tone ?? "accent", col = curCol = toneVar(tone), cCol = cHex(tone), sw = curSw = nd.stroke_w ?? 2.2;
        if (renderBasicShapeNode(gC, nd, vt, ctx.sl, segs, col, sw)) continue;
        const op = nd.op, fN = (x: number) => evalFn(nd.fn_id, x);

        if (op === "fn_explicit") {
          const dom = isArr(nd.domain) ? nd.domain : null, x0 = dom ? mx(vt.x0, +dom[0]) : vt.x0, x1 = dom ? mn(vt.x1, +dom[1]) : vt.x1, xSpE = x1 - x0;
          if (xSpE <= 0) continue;
          const vN = (nd.var as string) || "x", fE = { ...env }; let pY = NaN;
          samp(200, (u) => {
            const x = x0 + xSpE * u; fE[vN] = x; const y = ev(nd.expr, fE);
            if (!nf(y)) { pY = NaN; return null; }
            if (nd.detect_asymptotes !== false && nf(pY) && ab(y - pY) > 4 * ySp && y * pY < 0) { const sx = px(x - xSpE / 400); svgLn(gC, sx, vt.p, sx, vt.h - vt.p, toneVar("muted"), 1, true); pY = y; return null; }
            pY = y; return [x, y];
          }, !!nd.dashed);
        } else if (op === "fn_implicit" && c2d) {
          cDrawn = true;
          const gRes = stl ? mn(96, +(nd.grid ?? 96)) : 48, vals = gridEval(gRes, gRes, (e) => ev(nd.expr, e));
          c2d.strokeStyle = cCol; c2d.lineWidth = sw; c2d.beginPath();
          const dxW = xSp / gRes, dyW = ySp / gRes, px0 = vt.p, py0 = vt.h - vt.p, dxP = dxW * vt.sx, dyP = -dyW * vt.sy;
          const ip = (a: number, b: number, va: number, vb: number) => ab(vb - va) > 1e-12 ? a + ((b - a) * -va) / (vb - va) : 0.5 * (a + b);
          for (let iy = 0; iy < gRes; iy++) for (let ix = 0; ix < gRes; ix++) {
            const q = iy * (gRes + 1) + ix, v00 = vals[q], v10 = vals[q + 1], v11 = vals[q + gRes + 2], v01 = vals[q + gRes + 1];
            const m = +(v00 > 0) | (+(v10 > 0) << 1) | (+(v11 > 0) << 2) | (+(v01 > 0) << 3);
            if (!m || m === 15 || !nf(v00 + v10 + v11 + v01)) continue;
            const pxL = px0 + ix * dxP, pxR = pxL + dxP, pyB = py0 + iy * dyP, pyT = pyB + dyP;
            const ed = [ip(pxL, pxR, v00, v10), pyB, pxR, ip(pyB, pyT, v10, v11), ip(pxL, pxR, v01, v11), pyT, pxL, ip(pyB, pyT, v00, v01)];
            const seg = (a: number, b: number) => ln2d(ed[a * 2], ed[a * 2 + 1], ed[b * 2], ed[b * 2 + 1]);
            if (m === 5 || m === 10) { lE.x = vt.x0 + (ix + 0.5) * dxW; lE.y = vt.y0 + (iy + 0.5) * dyW; const s = (m === 5) === (ev(nd.expr, lE) > 0); seg(0, s ? 1 : 3); seg(s ? 2 : 1, s ? 3 : 2); }
            else seg(+MS_LUT[m * 2], +MS_LUT[m * 2 + 1]);
          }
          c2d.stroke();
        } else if (op === "fn_parametric" || op === "fn_polar") {
          const isP = op === "fn_parametric", rng = (isP ? nd.t_range : nd.theta_range) as [number, number] | undefined, t0 = rng ? +rng[0] : 0, t1 = rng ? +rng[1] : PI * 2, fE = { ...env };
          samp(clampNum(rnd(+(nd.samples ?? 180)), 24, 400), (u) => {
            const tv = t0 + (t1 - t0) * u;
            if (isP) { fE.t = tv; const x = ev(nd.x_expr, fE), y = ev(nd.y_expr, fE); return nf(x + y) ? [x, y] : null; }
            fE.theta = tv; const r = ev(nd.r_expr, fE); return nf(r) ? [r * cs(tv), r * sn(tv)] : null;
          });
        } else if (op === "conic_focus_directrix") {
          const ecc = ev(nd.e_expr, env), pV = ev(nd.p_expr, env), fA = isArr(nd.focus) ? nd.focus : [0, 0], fx = +fA[0], fy = +fA[1];
          if (nf(ecc + pV) && pV > 1e-6) {
            const rawO = String(nd.orientation_param ?? nd.orientation ?? "right"), ori = String(hasOwn(ctx.ps, rawO) ? ctx.ps[rawO] : rawO);
            const th0 = mx(0, "ruld".indexOf(ori[0])) * PI * 0.5;
            samp(260, (u) => { const th = PI * (2 * u - 1), dn = 1 - ecc * cs(th - th0), r = ab(dn) < 1e-3 ? NaN : (ecc * pV) / dn; return nf(r) && r >= 0 && r < 1e4 ? [fx + r * cs(th), fy + r * sn(th)] : null; });
            const c0 = cs(th0), s0 = sn(th0), dxD = fx - pV * c0, dyD = fy - pV * s0, sp = hy(xSp, ySp) * 2;
            curCol = toneVar("info"); curSw = 1.5; drawC([[dxD + s0 * sp, dyD - c0 * sp], [dxD - s0 * sp, dyD + c0 * sp]], true);
          }
        } else if (op === "tangent_secant") {
          const x0 = ev(nd.x0_expr, env), y0 = fN(x0);
          if (nf(x0 + y0)) {
            const hV = ev(nd.h_expr ?? 0, env), m = nf(hV) && ab(hV) > 1e-4 ? (fN(x0 + hV) - y0) / hV : (fN(x0 + 1e-5) - fN(x0 - 1e-5)) / 2e-5;
            if (nf(m)) drawC([[vt.x0, y0 + m * (vt.x0 - x0)], [vt.x1, y0 + m * (vt.x1 - x0)]]);
            setRef(svgCirc(gP, px(x0), py(y0), 4, col, "none", 0), nd);
          }
        } else if (op === "taylor_poly") {
          const x0 = ev(nd.x0_expr, env), ord = clampNum(rnd(+(env[String(nd.order_param)] ?? 1)), 0, 7), y0 = fN(x0);
          if (nf(x0 + y0)) {
            const coeffs = [y0], h = 0.04; let fct = 1;
            for (let k = 1; k <= ord; k++) { fct *= k; let der = 0, bin = 1; for (let j = 0; j <= k; j++) { const fv = fN(x0 + (j - k * 0.5) * h); der += ((k - j) % 2 ? -1 : 1) * bin * (nf(fv) ? fv : 0); bin = (bin * (k - j)) / (j + 1); } coeffs.push(der / (h ** k * fct)); }
            samp(140, (u) => { const x = vt.x0 + xSp * u, dx = x - x0; let v = 0; for (let k = coeffs.length; k--;) v = v * dx + coeffs[k]; return nf(v) ? [x, v] : null; }, true);
          }
        } else if ((op === "riemann_sum" || op === "area_between") && c2d) {
          cDrawn = true;
          const a = ev(nd.a_expr, env), b = ev(nd.b_expr, env);
          if (nf(a + b) && ab(b - a) > 1e-9) {
            c2d.fillStyle = cCol; c2d.globalAlpha = 0.24;
            if (op === "riemann_sum") {
              const nb = clampNum(rnd(+(env[String(nd.n_param)] ?? 8)), 1, 120), dx = (b - a) / nb, dxP = dx * vt.sx, px0 = px(a), py0 = py(0), rule = String(nd.rule ?? "left");
              for (let k = 0; k < nb; k++) {
                const xL = a + k * dx, xR = xL + dx, pxL = px0 + k * dxP, pxR = pxL + dxP, isT = rule === "trap";
                const yL = fN(isT || rule === "left" ? xL : rule === "right" ? xR : 0.5 * (xL + xR)), yR = isT ? fN(xR) : yL;
                if (nf(yL + yR)) { c2d.beginPath(); ln2d(pxL, py0, pxL, py(yL)); mv(pxR, py(yR), 1); mv(pxR, py0, 1); c2d.fill(); }
              }
            } else {
              c2d.beginPath();
              for (let i = 0; i <= 161; i++) {
                const k = i <= 80 ? i : 161 - i, x = a + ((b - a) * k) / 80, fid = i <= 80 ? nd.f_id : nd.g_id, y = fid ? evalFn(fid, x) : 0;
                mv(px(x), py(nf(y) ? y : 0), i);
              }
              c2d.fill();
            }
            c2d.globalAlpha = 1;
          }
        } else if (op === "slope_field" && c2d) {
          cDrawn = true;
          const sp = clampNum(+(nd.step_px ?? 24), 14, 48), st = vt.p + sp * 0.5;
          const f = (tx: number, ty: number) => { lE.x = tx; lE.y = ty; return ev(nd.dy_dx_expr, lE); };
          c2d.strokeStyle = cHex("muted"); c2d.lineWidth = 1.2; c2d.beginPath();
          for (let pxV = st; pxV <= vt.w - vt.p; pxV += sp) for (let pyV = st; pyV <= vt.h - vt.p; pyV += sp) {
            const m = f((pxV - vt.ox) / vt.sx, (vt.oy - pyV) / vt.sy); if (!nf(m)) continue;
            const s = -m * (vt.sy / vt.sx), dx = (sp * 0.32) / hy(1, s), dy = s * dx; ln2d(pxV - dx, pyV - dy, pxV + dx, pyV + dy);
          }
          c2d.stroke();
          if (isArr(nd.curve_init)) {
            const x0 = ev(nd.curve_init[0], env), y0 = ev(nd.curve_init[1], env);
            if (nf(x0 + y0)) for (const dir of [-1, 1]) {
              const res: Array<[number, number]> = [[x0, y0]], h = (xSp / 120) * dir, hh = 0.5 * h;
              let cx = x0, cy = y0;
              for (let s = 0; s < 120; s++) { const k1 = f(cx, cy), k2 = f(cx + hh, cy + hh * k1), k3 = f(cx + hh, cy + hh * k2), k4 = f(cx + h, cy + h * k3), dy = (h / 6) * (k1 + 2 * k2 + 2 * k3 + k4); if (!nf(dy) || (cx += h) < vt.x0 || cx > vt.x1) break; cy += dy; res.push([cx, cy]); }
              drawC(res);
            }
          }
        } else if (op === "dist_bar_balance") {
          const xsA = isArr(nd.xs) ? nd.xs : [], psE = isArr(nd.ps_exprs) ? nd.ps_exprs : [], len = mn(xsA.length, psE.length);
          if (len > 0) {
            const bw = clampNum(((vt.w - 2 * vt.p) / mx(len, 4)) * 0.55, 8, 28), yZ = py(0); let sW = 0, sXW = 0;
            for (let k = 0; k < len; k++) {
              const xV = +xsA[k], hV = ev(psE[k], env); if (!nf(xV + hV)) continue;
              sW += hV; sXW += xV * hV; const bx = px(xV), by = py(hV), cBar = hV >= 0 ? col : toneVar("risk");
              setRef(svgPath(gC, "M" + P(bx - bw * 0.5, mn(by, yZ)) + "h" + f1(bw) + "v" + f1(mx(1, ab(by - yZ))) + "h" + f1(-bw) + "Z", cBar, 1.6, cBar, 0.38), nd);
            }
            if (nd.show_fulcrum && ab(sW) > 1e-9) { const fx = px(sXW / sW); svgPath(gC, "M" + P(fx, yZ + 2) + "L" + P(fx - 8, yZ + 15) + "L" + P(fx + 8, yZ + 15) + "Z", "none", 0, toneVar("accent"), 1); }
          }
        } else if (op === "heatmap_2d_slice" && c2d) {
          cDrawn = true;
          const vals = gridEval(48, 36, (e) => mx(0, ev(nd.density_expr, e) || 0), true); let maxV = 1e-9;
          for (const v of vals) if (v > maxV) maxV = v;
          const cwC = (vt.w - 2 * vt.p) / 48, chC = (vt.h - 2 * vt.p) / 36; c2d.fillStyle = cCol;
          for (let iy = 0; iy < 36; iy++) for (let ix = 0; ix < 48; ix++) { const nm = vals[iy * 49 + ix] / maxV; if (nm >= 0.02) { c2d.globalAlpha = nm * 0.55; c2d.fillRect(vt.p + ix * cwC, vt.h - vt.p - (iy + 1) * chC, cwC + 0.6, chC + 0.6); } }
          c2d.globalAlpha = 1;
          if (nd.slice_pos_param) {
            const pv = +(env[String(nd.slice_pos_param)] ?? 0), isY = nd.slice_axis === "y", p = isY ? py(pv) : px(pv);
            setRef(svgLn(gC, isY ? vt.p : p, isY ? p : vt.p, isY ? vt.w - vt.p : p, isY ? p : vt.h - vt.p, toneVar("info"), 1.8, true), nd);
          }
        }
      }
      renderMarksSvg(gM, scene, vt, ctx.sl, env, ec, lbls, hid);
      svg.append(gC, gM);
    }, undefined, undefined, (st, vt) => {
      canvas = doc!.createElement("canvas");
      const dpr = win ? mn(win.devicePixelRatio || 1, 2) : 1;
      cw = mn(1280, rnd(vt.w * dpr)); ch = mn(840, rnd(vt.h * dpr));
      canvas.width = cw; canvas.height = ch;
      canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;pointer-events:none";
      st.appendChild(canvas);
    }, {
      onExp: (svgS, _th, maxB) => {
        if (!cDrawn || !canvas || !doc) return svgS;
        for (const sc of [0.5, 0.35, 0.25]) {
          const oc = doc.createElement("canvas");
          oc.width = mx(64, rnd(vwS * sc)); oc.height = mx(40, rnd(vhS * sc));
          oc.getContext?.("2d")?.drawImage(canvas, 0, 0, oc.width, oc.height);
          try {
            const uri = oc.toDataURL("image/png");
            if (svgS.length + uri.length < maxB) return svgS.replace(/^(<svg[^>]*>(?:\s*<rect[^>]*\/?>(?:\s*<\/rect>)?)?)/i, (_, h: string) => h + '<image x="0" y="0" width="' + vwS + '" height="' + vhS + '" href="' + uri + '"/>');
          } catch { break; }
        }
        return svgS;
      },
    });
}

autoBootGeom("analytic2d", mountAnalytic2D);

const LucernAnalytic2D = { mount: mountAnalytic2D };
export default LucernAnalytic2D;
