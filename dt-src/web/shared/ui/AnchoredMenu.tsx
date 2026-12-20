"use client";

import { useContext, useLayoutEffect, useState, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from "react";
import { createPortal } from "react-dom";
import {
  collectProtectedSubmitRects,
  computeSafeFloatingPosition,
  toRectLike,
} from "./floating-collision";
import { OverlayDepth } from "./overlay-stack";
import { type TooltipAlign, type TooltipSide } from "./tooltip-position";
import { useMenuPopover } from "./useMenuPopover";

export function AnchoredMenu({
  anchor,
  setOpen,
  label,
  testId,
  side = "top",
  align = "center",
  snipBar = false,
  className = "",
  children,
}: {
  anchor: RefObject<HTMLElement | null>;
  setOpen: Dispatch<SetStateAction<boolean>>;
  label: string;
  testId?: string;
  side?: TooltipSide;
  align?: TooltipAlign;
  snipBar?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const menuRef = useMenuPopover<HTMLDivElement>(true, setOpen, anchor);
  const depth = useContext(OverlayDepth);
  const [layout, setLayout] = useState<{
    left: number;
    top: number;
    side: TooltipSide;
    maxHeight: number | null;
  }>({ left: -9999, top: -9999, side, maxHeight: null });

  useLayoutEffect(() => {
    const trigger = anchor.current;
    const panel = menuRef.current;
    if (!panel || !trigger) return;
    const position = () => {
      const triggerRect = toRectLike(trigger.getBoundingClientRect());
      // Use transform-invariant offsetWidth/offsetHeight/scrollHeight first so the 120ms
      // scale(0.96 -> 1) entrance animation never under-measures the settled menu box,
      // and temporary compact clamping never traps a resized viewport.
      const panelRect = panel.getBoundingClientRect();
      const panelWidth = panel.offsetWidth || panelRect.width || 220;
      const naturalHeight = Math.max(panel.offsetHeight, panel.scrollHeight);
      const panelHeight = Math.min(540, naturalHeight || panelRect.height || 120);
      const placed = computeSafeFloatingPosition({
        anchor: triggerRect,
        panel: {
          width: panelWidth,
          height: panelHeight,
          minHeight: 72,
        },
        preferredSide: side,
        align,
        viewport: { width: window.innerWidth, height: window.innerHeight },
        gap: 8,
        margin: 8,
        avoidRects: collectProtectedSubmitRects(panel),
      });
      const nextMaxH = Math.min(540, placed.maxHeight);
      setLayout((prev) =>
        prev.left === placed.left &&
        prev.top === placed.top &&
        prev.side === placed.side &&
        prev.maxHeight === nextMaxH
          ? prev
          : { left: placed.left, top: placed.top, side: placed.side, maxHeight: nextMaxH },
      );
    };
    position();
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(position) : undefined;
    observer?.observe(panel);
    observer?.observe(trigger);
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", position, true);
    };
  }, [align, anchor, menuRef, side]);

  return createPortal(
    <div
      role="menu"
      aria-label={label}
      ref={menuRef}
      data-anchored-menu=""
      data-side={layout.side}
      data-align={align}
      data-study-actions=""
      data-snip-action-bar={snipBar ? "true" : undefined}
      data-testid={testId}
      style={{
        left: `${layout.left}px`,
        top: `${layout.top}px`,
        ...(layout.maxHeight !== null ? { maxHeight: `${layout.maxHeight}px` } : {}),
      }}
      className={`fixed ${depth ? "z-modal-popover" : "z-popover"} grid max-h-[min(65vh,24rem)] max-w-[calc(100vw-1rem)] overflow-auto overscroll-contain rounded-xl border border-border bg-popover p-1.5 text-popover-foreground shadow-[var(--shadow-raised)] ${className}`}
    >
      {children}
    </div>,
    anchor.current?.closest<HTMLElement>('[role="dialog"], [role="alertdialog"]') ?? document.body,
  );
}
