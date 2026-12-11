"use client";

import { useContext, useLayoutEffect, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from "react";
import { createPortal } from "react-dom";
import { OverlayDepth } from "./overlay-stack";
import { placeTooltip, type TooltipAlign, type TooltipSide } from "./tooltip-position";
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
  const menu = useMenuPopover<HTMLDivElement>(true, setOpen, anchor);
  const depth = useContext(OverlayDepth);
  useLayoutEffect(() => {
    const trigger = anchor.current;
    const panel = menu.current;
    if (!panel || !trigger) return;
    const position = () => {
      const { left, top } = placeTooltip(
        trigger.getBoundingClientRect(),
        panel.getBoundingClientRect(),
        side,
        innerWidth,
        innerHeight,
        align,
      );
      Object.assign(panel.style, { left: `${left}px`, top: `${top}px` });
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
  }, [align, anchor, menu, side]);

  return createPortal(
    <div role="menu" aria-label={label} ref={menu} data-study-actions="" data-snip-action-bar={snipBar ? "true" : undefined} data-testid={testId}
      className={`fixed ${depth ? "z-modal-popover" : "z-popover"} grid max-h-[min(65vh,24rem)] max-w-[calc(100vw-1rem)] overflow-auto overscroll-contain rounded-xl border border-border bg-popover p-1.5 text-popover-foreground shadow-[var(--shadow-raised)] ${className}`}>
      {children}
    </div>,
    anchor.current?.closest<HTMLElement>('[role="dialog"], [role="alertdialog"]') ?? document.body,
  );
}
