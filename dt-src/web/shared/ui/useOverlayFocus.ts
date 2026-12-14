"use client";

import { useContext, useLayoutEffect, useRef } from "react";
import { isTopOverlay, OverlayDepth, registerOverlay } from "./overlay-stack";

const selectable = 'button, a[href], input, textarea, select, [tabindex], [contenteditable="true"]';

/** Use the same capture-phase Escape stack as Dialog, including portalled children. */
export function useOverlayFocus<T extends HTMLElement>(
  open: boolean,
  dismiss: () => void,
  modal = false,
) {
  const root = useRef<T>(null);
  const close = useRef(dismiss);
  const depth = useContext(OverlayDepth) + 1;
  useLayoutEffect(() => { close.current = dismiss; });
  useLayoutEffect(() => {
    const el = root.current;
    if (!open || !el) return;
    const trigger = document.activeElement;
    const unregister = registerOverlay({ root: el, depth, modal, onEscape: () => close.current() });
    const controls = () => Array.from(el.querySelectorAll<HTMLElement>(selectable)).filter(
      (item) => item.tabIndex >= 0 && !item.matches(":disabled") && item.getClientRects().length &&
        getComputedStyle(item).visibility !== "hidden",
    );
    const onTab = (event: KeyboardEvent) => {
      if (event.key !== "Tab" || !isTopOverlay(el)) return;
      const items = controls();
      const index = items.indexOf(document.activeElement as HTMLElement);
      if (index < 0 || (event.shiftKey ? index === 0 : index === items.length - 1)) {
        event.preventDefault();
        event.stopPropagation();
        (items[event.shiftKey ? items.length - 1 : 0] ?? el).focus();
      }
    };
    document.addEventListener("keydown", onTab, true);
    if (modal || !el.matches("input")) (controls()[0] ?? el).focus({ preventScroll: true });
    return () => {
      document.removeEventListener("keydown", onTab, true);
      const restore = el.contains(document.activeElement) || document.activeElement === document.body;
      unregister();
      if (restore && trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, [open, depth, modal]);
  return { root, depth };
}
