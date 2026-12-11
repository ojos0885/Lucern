"use client";

import { useContext, useEffect, useRef, type Dispatch, type RefObject, type SetStateAction } from "react";
import { isImeComposing } from "@/lib/ime";
import { isTopOverlay, OverlayDepth, registerOverlay } from "./overlay-stack";

/**
 * Menu-button behaviour for a small popover: focus the first item on open,
 * close on outside pointer or Escape (returning focus to the trigger), and
 * move between `[role="menuitem"]`s with the arrow keys.
 */
export function useMenuPopover<T extends HTMLElement>(
  open: boolean,
  setOpen: Dispatch<SetStateAction<boolean>>,
  anchorRef?: RefObject<HTMLElement | null>,
) {
  const rootRef = useRef<T>(null);
  const depth = useContext(OverlayDepth);
  useEffect(() => {
    if (!open) return;
    const root = rootRef.current;
    if (!root) return;
    const anchor = anchorRef?.current ?? root;
    const trigger = anchor.querySelector<HTMLElement>('[aria-haspopup="menu"]');
    const unregister = registerOverlay({
      root,
      modal: false,
      depth: depth + 1,
      onEscape: () => {
        setOpen(false);
        trigger?.focus({ preventScroll: true });
      },
    });
    const itemSelector = '[role="menuitem"], [role="menuitemradio"]';
    const selected = root?.querySelector<HTMLElement>(
      '[role="menuitem"][aria-current="page"], [role="menuitemradio"][aria-checked="true"]',
    );
    (selected ?? root?.querySelector<HTMLElement>(itemSelector))?.focus({
      preventScroll: true,
    });
    const dismiss = (event: PointerEvent) => {
      if (isTopOverlay(root) && !root.contains(event.target as Node) && !anchor.contains(event.target as Node)) setOpen(false);
    };
    const keys = (event: KeyboardEvent) => {
      if (!isTopOverlay(root) || isImeComposing(event)) return;
      if (event.key === "Tab" && anchorRef) {
        setOpen(false);
        trigger?.focus({ preventScroll: true });
        return;
      }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      const items = [...(root?.querySelectorAll<HTMLElement>(itemSelector) ?? [])];
      if (items.length === 0) return;
      const index = items.indexOf(document.activeElement as HTMLElement);
      const next = event.key === "ArrowDown" ? index + 1 : index < 0 ? items.length - 1 : index - 1;
      items[(next + items.length) % items.length]?.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", keys);
    return () => {
      unregister();
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", keys);
    };
  }, [open, setOpen, anchorRef, depth]);
  return rootRef;
}
