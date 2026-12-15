"use client";

import { useCallback, useEffect, type DependencyList, type RefObject } from "react";
import {
  buildElasticBracePath,
  buildSingleConnectorPath,
  getBraceSpec,
  type BraceDirection,
  type BraceLevel,
} from "./bracePath";

const SVG_NS = "http://www.w3.org/2000/svg";

function isVisibleInLayout(el: Element): boolean {
  let cur: Element | null = el;
  while (cur && cur instanceof HTMLElement) {
    if (cur.style.display === "none") return false;
    const cs = window.getComputedStyle(cur);
    if (cs.display === "none") return false;
    cur = cur.parentElement;
  }
  return true;
}

interface BracePlan {
  slot: HTMLElement;
  level: BraceLevel;
  h: number;
  anchorY: number;
  single: boolean;
}

interface RailPlan {
  el: HTMLElement;
  top: number;
  h: number;
}

function updateSvgElement(
  container: HTMLElement,
  width: number,
  heightInt: number,
  pathD: string,
  strokeVar: string,
  strokeWidth: number,
): void {
  let svg = container.querySelector(":scope > svg");
  if (!svg) {
    svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("aria-hidden", "true");
    container.textContent = "";
    container.appendChild(svg);
  }
  svg.setAttribute("width", String(width));
  svg.setAttribute("height", String(heightInt));
  svg.setAttribute("viewBox", `0 0 ${width} ${heightInt}`);

  let path = svg.querySelector("path");
  if (!path) {
    path = document.createElementNS(SVG_NS, "path");
    path.setAttribute("fill", "none");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    path.setAttribute("vector-effect", "non-scaling-stroke");
    svg.appendChild(path);
  }
  path.setAttribute("d", pathD);
  path.setAttribute("stroke", strokeVar);
  path.setAttribute("stroke-width", String(strokeWidth));
}

/**
 * Single pass of strict Read-Before-Write brace measurement & SVG path mutation.
 * Returns max delta in pixels compared to previous written heights.
 */
export function measureAndDrawAllBraces(
  root: HTMLElement,
  scale = 1.0,
): number {
  const safeScale = scale > 0 && Number.isFinite(scale) ? scale : 1.0;

  // PASS 1 (READ ALL): collect all geometry without interleaving DOM writes
  const groups = Array.from(root.querySelectorAll<HTMLElement>("[data-brace-group]"));
  const bracePlans: BracePlan[] = [];

  for (const grp of groups) {
    if (!isVisibleInLayout(grp)) continue;
    const rawLevel = Number(grp.getAttribute("data-brace-level") || 2);
    const level: BraceLevel = rawLevel === 1 ? 1 : rawLevel === 3 ? 3 : 2;
    const slot = grp.querySelector<HTMLElement>(":scope > [data-brace-slot]");
    const childrenBox = grp.querySelector<HTMLElement>(":scope > [data-brace-children]");
    const labelCol = grp.querySelector<HTMLElement>(":scope > .ks-brace-label-col");
    if (!slot || !childrenBox) continue;

    const boxRect = childrenBox.getBoundingClientRect();
    const h = boxRect.height / safeScale;
    if (h <= 2) continue;

    const visibleChildren = Array.from(childrenBox.children).filter(
      (child) => isVisibleInLayout(child),
    );
    if (visibleChildren.length === 0) {
      slot.textContent = "";
      slot.dataset.braceHeight = "0";
      continue;
    }

    let anchorY = h / 2;
    if (labelCol) {
      const lblRect = labelCol.getBoundingClientRect();
      const lblCenter = (lblRect.top + lblRect.height / 2 - boxRect.top) / safeScale;
      if (Number.isFinite(lblCenter)) {
        anchorY = lblCenter;
      }
    }

    let effectiveItemCount = visibleChildren.length;
    if (
      effectiveItemCount === 1 &&
      visibleChildren[0].classList.contains("ks-branch-body-grid")
    ) {
      const textCol = visibleChildren[0].querySelector(".ks-branch-text-col");
      if (textCol) {
        const visRows = Array.from(textCol.children).filter(
          (row) =>
            isVisibleInLayout(row) && !row.classList.contains("ks-add-note-btn"),
        );
        effectiveItemCount = visRows.length;
      }
    }
    if (
      effectiveItemCount === 1 &&
      (visibleChildren[0].classList.contains("ks-footer-grid") ||
        visibleChildren[0].classList.contains("ks-atlas-overview-pillar-body"))
    ) {
      effectiveItemCount = Array.from(visibleChildren[0].children).filter((row) =>
        isVisibleInLayout(row),
      ).length;
    }

    bracePlans.push({
      slot,
      level,
      h,
      anchorY,
      single: effectiveItemCount <= 1,
    });
  }

  const railPlans: RailPlan[] = [];
  const axiomLayouts = Array.from(
    root.querySelectorAll<HTMLElement>("[data-axiom-layout]"),
  );
  for (const axiomLayout of axiomLayouts) {
    if (!isVisibleInLayout(axiomLayout)) continue;
    const rail = axiomLayout.querySelector<HTMLElement>("[data-axiom-rail]");
    if (!rail) continue;

    const railTop = rail.getBoundingClientRect().top;
    const upEls = [
      axiomLayout.querySelector<HTMLElement>('[data-tier-role="up_2"]'),
      axiomLayout.querySelector<HTMLElement>('[data-tier-role="up_1"]'),
    ].filter((el): el is HTMLElement => Boolean(el && isVisibleInLayout(el)));

    const downEls = [
      axiomLayout.querySelector<HTMLElement>('[data-tier-role="down_1"]'),
      axiomLayout.querySelector<HTMLElement>('[data-tier-role="down_2"]'),
    ].filter((el): el is HTMLElement => Boolean(el && isVisibleInLayout(el)));

    if (upEls.length > 0) {
      const rects = upEls.map((el) => el.getBoundingClientRect());
      const topMost = Math.min(...rects.map((r) => r.top));
      const bottomMost = Math.max(...rects.map((r) => r.bottom));
      const upTop = (topMost - railTop) / safeScale + 4;
      const upH = Math.max(36, (bottomMost - topMost) / safeScale - 8);
      const upSpan = rail.querySelector<HTMLElement>('[data-rail-span="up"]');
      if (upSpan && upH > 2) {
        railPlans.push({ el: upSpan, top: upTop, h: upH });
      }
    }

    if (downEls.length > 0) {
      const rects = downEls.map((el) => el.getBoundingClientRect());
      const topMost = Math.min(...rects.map((r) => r.top));
      const bottomMost = Math.max(...rects.map((r) => r.bottom));
      const dnTop = (topMost - railTop) / safeScale + 4;
      const dnH = Math.max(36, (bottomMost - topMost) / safeScale - 8);
      const dnSpan = rail.querySelector<HTMLElement>('[data-rail-span="down"]');
      if (dnSpan && dnH > 2) {
        railPlans.push({ el: dnSpan, top: dnTop, h: dnH });
      }
    }
  }

  // PASS 2 (WRITE ALL): mutate SVG paths & dimensions in a single batch
  let maxDelta = 0;

  for (const plan of bracePlans) {
    const spec = getBraceSpec(plan.level);
    const hInt = Math.ceil(plan.h);
    const prevH = Number(plan.slot.dataset.braceHeight || 0);
    maxDelta = Math.max(maxDelta, Math.abs(hInt - prevH));

    const pathD = plan.single
      ? buildSingleConnectorPath(plan.h, plan.level, plan.anchorY)
      : buildElasticBracePath(plan.h, plan.level, "left", plan.anchorY);

    plan.slot.style.width = `${spec.width}px`;
    plan.slot.dataset.braceSingle = plan.single ? "true" : "false";
    plan.slot.dataset.braceHeight = String(hInt);

    updateSvgElement(
      plan.slot,
      spec.width,
      hInt,
      pathD,
      spec.colorVar,
      spec.strokeWidth,
    );
  }

  const railSpec = getBraceSpec(1);
  for (const rp of railPlans) {
    const hInt = Math.ceil(rp.h);
    const prevH = Number(rp.el.dataset.railHeight || 0);
    maxDelta = Math.max(maxDelta, Math.abs(hInt - prevH));

    rp.el.style.top = `${Math.round(rp.top)}px`;
    rp.el.style.height = `${hInt}px`;
    rp.el.dataset.railHeight = String(hInt);

    const svgHost = rp.el.querySelector<HTMLElement>("[data-rail-svg]");
    if (svgHost) {
      const pathD = buildElasticBracePath(hInt, 1, "right", hInt / 2);
      updateSvgElement(
        svgHost,
        railSpec.width,
        hInt,
        pathD,
        railSpec.colorVar,
        railSpec.strokeWidth,
      );
    }
  }

  return maxDelta;
}

/**
 * Multi-pass settling loop (maxPasses = 3) to handle secondary line wraps after initial render.
 */
export function settleBraces(
  root: HTMLElement,
  scale = 1.0,
  maxPasses = 3,
): void {
  for (let pass = 0; pass < maxPasses; pass += 1) {
    const delta = measureAndDrawAllBraces(root, scale);
    if (delta <= 0.5) break;
  }
}

export interface BraceSlotProps {
  level: BraceLevel;
  direction?: BraceDirection;
}

export function BraceSlot({ level, direction = "left" }: BraceSlotProps) {
  const spec = getBraceSpec(level);
  const initialH = 40;
  const initialPath = buildElasticBracePath(initialH, level, direction);

  return (
    <div
      className="ks-brace-svg-col"
      data-brace-slot=""
      data-brace-level={level}
      data-brace-single="false"
      style={{ width: `${spec.width}px` }}
    >
      <svg
        width={spec.width}
        height={initialH}
        viewBox={`0 0 ${spec.width} ${initialH}`}
        aria-hidden="true"
      >
        <path
          d={initialPath}
          fill="none"
          stroke={spec.colorVar}
          strokeWidth={spec.strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </div>
  );
}

/**
 * Coordinates ResizeObserver + requestAnimationFrame two-pass Read-Before-Write
 * brace settlement for a sheet container.
 */
export function useBraceSettlementCoordinator(
  containerRef: RefObject<HTMLElement | null>,
  deps: DependencyList,
  options?: {
    getScale?: () => number;
    onSettled?: () => void;
  },
): () => void {
  const getScale = options?.getScale;
  const onSettled = options?.onSettled;

  const runSettlement = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const scale = getScale ? getScale() : 1.0;
    settleBraces(el, scale, 3);
    onSettled?.();
  }, [containerRef, getScale, onSettled]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let rafId = 0;
    let disposed = false;

    const schedule = () => {
      if (disposed || rafId) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = 0;
        if (!disposed) {
          runSettlement();
        }
      });
    };

    schedule();

    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(() => {
        schedule();
      });
      ro.observe(el);
    }

    return () => {
      disposed = true;
      if (rafId) window.cancelAnimationFrame(rafId);
      ro?.disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [containerRef, runSettlement, ...deps]);

  return runSettlement;
}
