export type BraceLevel = 1 | 2 | 3;
export type BraceDirection = "left" | "right";

export interface BraceSpec {
  width: number;
  radius: number;
  strokeWidth: number;
  colorVar: string;
}

export const BRACE_SPECS: Readonly<Record<BraceLevel, BraceSpec>> = {
  1: { width: 18, radius: 7.2, strokeWidth: 1.5, colorVar: "var(--ks-brace-l1)" },
  2: { width: 14, radius: 5.8, strokeWidth: 1.3, colorVar: "var(--ks-brace-l2)" },
  3: { width: 11, radius: 4.5, strokeWidth: 1.15, colorVar: "var(--ks-brace-l3)" },
};

export function getBraceSpec(level: number): BraceSpec {
  if (level === 1) return BRACE_SPECS[1];
  if (level === 3) return BRACE_SPECS[3];
  return BRACE_SPECS[2];
}

/**
 * Elastic 6-segment C^1 cubic Bezier brace path generator (SPEC-04 §1.2).
 * Never uses scaleY stretching: terminal radii, tip curvature, horizontal span W,
 * and stroke width remain constant while only upper/lower vertical arms stretch.
 */
export function buildElasticBracePath(
  height: number,
  level: BraceLevel | number,
  direction: BraceDirection = "left",
  anchorY?: number,
): string {
  const spec = getBraceSpec(level);
  const W = spec.width;
  const H = Math.max(18, Number.isFinite(height) ? height : 18);
  const padY = 2.0;
  const y0 = padY;
  const y1 = Math.max(y0 + 12, H - padY);
  const hEff = y1 - y0;
  const r = Math.min(spec.radius, hEff / 4.15);
  const k = 0.62;

  const defaultMid = (y0 + y1) / 2;
  const rawTip =
    typeof anchorY === "number" && Number.isFinite(anchorY) ? anchorY : defaultMid;
  const yTip = Math.max(y0 + 2 * r, Math.min(y1 - 2 * r, rawTip));

  const xMid = Math.floor(W / 2) + 0.5;
  const xTip = direction === "right" ? W - 1.2 : 1.2;
  const xEnd = direction === "right" ? 1.2 : W - 1.2;

  const dxEnd = xEnd - xMid;
  const dxTip = xTip - xMid;
  const f = (n: number) => Number(n.toFixed(2));

  return [
    `M ${f(xEnd)} ${f(y0)}`,
    `C ${f(xEnd - k * dxEnd)} ${f(y0)}, ${f(xMid)} ${f(y0 + (1 - k) * r)}, ${f(xMid)} ${f(y0 + r)}`,
    `L ${f(xMid)} ${f(yTip - r)}`,
    `C ${f(xMid)} ${f(yTip - (1 - k) * r)}, ${f(xTip - k * dxTip)} ${f(yTip)}, ${f(xTip)} ${f(yTip)}`,
    `C ${f(xTip - k * dxTip)} ${f(yTip)}, ${f(xMid)} ${f(yTip + (1 - k) * r)}, ${f(xMid)} ${f(yTip + r)}`,
    `L ${f(xMid)} ${f(y1 - r)}`,
    `C ${f(xMid)} ${f(y1 - (1 - k) * r)}, ${f(xEnd - k * dxEnd)} ${f(y1)}, ${f(xEnd)} ${f(y1)}`,
  ].join(" ");
}

/**
 * Single-child degradation: horizontal connector line when visible child count <= 1.
 */
export function buildSingleConnectorPath(
  height: number,
  level: BraceLevel | number,
  anchorY?: number,
): string {
  const spec = getBraceSpec(level);
  const W = spec.width;
  const H = Math.max(18, Number.isFinite(height) ? height : 18);
  const rawY =
    typeof anchorY === "number" && Number.isFinite(anchorY) ? anchorY : H / 2;
  const clampedY = Math.max(4, Math.min(H - 4, rawY));
  const y = Math.round(clampedY) + 0.5;
  return `M 2.0 ${y} L ${(W - 3.0).toFixed(1)} ${y}`;
}
