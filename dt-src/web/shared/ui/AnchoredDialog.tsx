"use client";

import {
  useContext,
  useEffectEvent,
  useLayoutEffect,
  type CSSProperties,
  type ReactNode,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import { isTopOverlay, OverlayDepth, registerOverlay } from "./overlay-stack";

interface AnchoredDialogProps {
  anchor: RefObject<HTMLElement | null>;
  panel: RefObject<HTMLDivElement | null>;
  onDismiss: () => void;
  outsidePress?: "pointerdown" | "mousedown";
  focusPanel?: boolean;
  id?: string;
  label: string;
  className: string;
  style: CSSProperties;
  children: ReactNode;
}

/** A non-modal dialog. Keep Tab navigation free and restore focus only on Escape. */
export function AnchoredDialog({
  anchor,
  panel,
  onDismiss,
  outsidePress = "pointerdown",
  focusPanel = false,
  id,
  label,
  className,
  style,
  children,
}: AnchoredDialogProps) {
  const depth = useContext(OverlayDepth) + 1;
  const dismiss = useEffectEvent(onDismiss);
  useLayoutEffect(() => {
    const root = panel.current;
    const trigger = anchor.current;
    if (!root) return;
    const unregister = registerOverlay({
      root,
      depth,
      modal: false,
      onEscape() {
        dismiss();
        trigger?.focus({ preventScroll: true });
      },
    });
    const outside = (event: Event) => {
      const target = event.target;
      if (!(target instanceof Node) || !isTopOverlay(root)) return;
      if (!root.contains(target) && !trigger?.contains(target)) dismiss();
    };
    document.addEventListener(outsidePress, outside);
    if (focusPanel) root.focus({ preventScroll: true });
    return () => {
      document.removeEventListener(outsidePress, outside);
      unregister();
    };
  }, [anchor, depth, focusPanel, outsidePress, panel]);

  return createPortal(
    <OverlayDepth.Provider value={depth}>
      <div
        ref={panel}
        id={id}
        role="dialog"
        aria-label={label}
        tabIndex={focusPanel ? -1 : undefined}
        className={className}
        style={style}
      >
        {children}
      </div>
    </OverlayDepth.Provider>,
    document.body,
  );
}
