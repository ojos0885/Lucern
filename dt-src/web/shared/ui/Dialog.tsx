"use client";

import {
  useContext, useEffect, useLayoutEffect, useState, useSyncExternalStore,
  useId,
  useRef,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { registerOverlay, isTopOverlay, OverlayDepth } from "./overlay-stack";
import { X } from "lucide-react";
import { IconButton } from "./IconButton";
import { cn } from "./styles";

const subscribe = () => () => {};
const clientSnapshot = () => true;
const serverSnapshot = () => false;

const FOCUSABLE =
  'a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex="-1"]), [contenteditable="true"]';

function tabStops(root: HTMLElement) {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    el => el.tabIndex >= 0 && !el.closest('[hidden], [inert], .hidden, [aria-hidden="true"]') &&
      !el.matches(':disabled, input[type="hidden"]'),
  );
}

export interface DialogProps {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  description?: string;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg" | "xl";
  closeLabel?: string;
  closeOnBackdrop?: boolean;
  closeOnEscape?: boolean;
  busy?: boolean;
  alert?: boolean;
  className?: string;
  bodyClassName?: string;
  layerTestId?: string;
}

const widths = {
  sm: "max-w-sm",
  md: "max-w-lg",
  lg: "max-w-2xl",
  xl: "max-w-4xl",
};

const DIALOG_EXIT_MS = 100;

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function Dialog({
  open,
  title,
  children,
  onClose,
  description,
  footer,
  size = "md",
  closeLabel = "Close",
  closeOnBackdrop = true,
  closeOnEscape = true,
  busy = false,
  alert = false,
  className,
  bodyClassName,
  layerTestId,
}: DialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const depth = useContext(OverlayDepth) + 1;
  const ready = useSyncExternalStore(subscribe, clientSnapshot, serverSnapshot);
  const dismiss = useRef(() => {});
  useLayoutEffect(() => { dismiss.current = () => { if (closeOnEscape && !busy) onClose(); }; }, [onClose, closeOnEscape, busy]);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const root = dialogRef.current;
    if (!open || !ready || !root) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const unregister = registerOverlay({root, depth, modal: true, onEscape: () => dismiss.current()});
    const frame = requestAnimationFrame(() => {
      if (!isTopOverlay(root)) return;
      const firstBodyFocusable = tabStops(root).find((el) => !el.hasAttribute("data-dialog-close"));
      (root.querySelector<HTMLElement>("[data-autofocus]") ?? firstBodyFocusable ?? root).focus();
    });
    return () => {
      cancelAnimationFrame(frame);
      const ownedFocus = root.contains(document.activeElement) || document.activeElement === document.body;
      unregister();
      if (ownedFocus && previous?.isConnected) previous.focus();
    };
  }, [open, ready, depth]);

  const [prevOpen, setPrevOpen] = useState(open);
  const [exiting, setExiting] = useState(false);

  if (open !== prevOpen) {
    setPrevOpen(open);
    if (open) {
      setExiting(false);
    } else if (!prefersReducedMotion()) {
      setExiting(true);
    }
  }

  useEffect(() => {
    if (!exiting) return;
    const timer = window.setTimeout(() => setExiting(false), DIALOG_EXIT_MS);
    return () => window.clearTimeout(timer);
  }, [exiting]);

  const closing = !open && exiting;

  if (!ready || (!open && !exiting)) return null;

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "Tab" || !isTopOverlay(dialogRef.current)) return;
    const focusable = tabStops(event.currentTarget);
    if (focusable.length === 0) {
      event.preventDefault();
      dialogRef.current?.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && (document.activeElement === first || document.activeElement === event.currentTarget)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const handleBackdrop = (event: MouseEvent<HTMLDivElement>) => {
    if (event.target === event.currentTarget && isTopOverlay(dialogRef.current) && closeOnBackdrop && !busy) {
      onClose();
    }
  };

  return createPortal(
    <OverlayDepth.Provider value={depth}>
    <div data-dialog-layer="" data-testid={layerTestId}
      data-state={closing ? "closing" : "open"}
      aria-hidden={closing || undefined}
      inert={closing || undefined}
      className={cn(
        depth > 1 ? "z-confirm" : "z-modal",
        "fixed inset-0 flex items-center justify-center bg-[var(--overlay)] p-4 backdrop-blur-[2px]",
        closing && "pointer-events-none",
      )}
      onMouseDown={closing ? undefined : handleBackdrop}
    >
      <div
        ref={dialogRef}
        data-state={closing ? "closing" : "open"}
        role={closing ? undefined : alert ? "alertdialog" : "dialog"}
        aria-modal={closing ? undefined : "true"}
        aria-labelledby={closing ? undefined : titleId}
        aria-describedby={!closing && description ? descriptionId : undefined}
        aria-busy={busy || undefined}
        tabIndex={-1}
        onKeyDown={closing ? undefined : handleKeyDown}
        className={cn(
          "surface-raised dt-dialog-panel flex max-h-[min(90vh,52rem)] w-full flex-col overflow-hidden rounded-xl border border-border text-foreground",
          widths[size],
          className,
        )}
      >
        <header className={cn(
          "flex shrink-0 justify-between gap-4 border-b border-border px-5",
          description ? "items-start py-4" : "items-center py-2.5",
        )}>
          <div className="min-w-0">
            <h2 id={titleId} className="text-base font-semibold leading-6">
              {title}
            </h2>
            {description ? (
              <p
                id={descriptionId}
                className="mt-1 text-sm leading-5 text-muted-foreground"
              >
                {description}
              </p>
            ) : null}
          </div>
          <IconButton
            label={closeLabel}
            data-dialog-close="true"
            className="min-h-11 min-w-11"
            icon={<X aria-hidden className="h-4 w-4" />}
            size="sm"
            disabled={busy}
            onClick={onClose}
          />
        </header>
        <div className={cn("min-h-0 flex-1 overflow-y-auto px-5 py-4", bodyClassName)}>
          {children}
        </div>
        {footer ? (
          <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-5 py-4">
            {footer}
          </footer>
        ) : null}
      </div>
    </div>
    </OverlayDepth.Provider>, document.body,
  );
}
