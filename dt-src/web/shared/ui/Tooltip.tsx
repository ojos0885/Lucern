"use client";

import {
  cloneElement,
  isValidElement,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactElement,
} from "react";
import type { TooltipSide } from "./tooltip-position";
import type { Shortcut } from "@/lib/shortcuts";

const loadTooltipLayer = () => import("./TooltipLayer");
const recentHoverExit = new WeakMap<Document, number>();
const hoverGraceMs = 300;
const TooltipLayer = lazy(loadTooltipLayer);

function isNestedControl(target: EventTarget): boolean {
  return target instanceof Element &&
    Boolean(target.closest("button, a, input, select, textarea"));
}

export interface TooltipProps {
  label: string;
  description?: string;
  children: ReactElement<{ "aria-describedby"?: string }>;
  /** Choose a semantic wrapper when a span cannot contain the trigger. */
  as?: "span" | "div" | "li";
  /** Anchor floating tooltips to the wrapper or its first child element. */
  anchorTarget?: "wrapper" | "child";
  className?: string;
  side?: TooltipSide;
  delay?: number;
  /** Suppress a tooltip while its trigger owns an open popover or menu. */
  suppressed?: boolean;
  /** Keys that trigger the same action, printed after the label. */
  shortcut?: Shortcut;
}

export function Tooltip({
  label,
  description,
  children,
  as: Wrapper = "span",
  anchorTarget = "wrapper",
  className,
  side = "bottom",
  delay = 380,
  suppressed = false,
  shortcut,
}: TooltipProps) {
  const id = useId();
  const wrapperRef = useRef<HTMLElement>(null);
  const setWrapperRef = useCallback((node: HTMLElement | null) => {
    wrapperRef.current = node;
  }, []);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hoverRef = useRef(false);
  const keyboardFocusRef = useRef(false);
  const pointerFocusRef = useRef(false);
  const touchRef = useRef(false);
  const [visible, setVisible] = useState(false);
  const [instant, setInstant] = useState(false);
  const hoverShown = useRef(false);
  const [layerMounted, setLayerMounted] = useState(false);
  const renderedVisible = visible && !suppressed;
  const markLayerMounted = useCallback(() => setLayerMounted(true), []);

  const clearTimer = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = null;
  }, []);
  const hide = useCallback(() => {
    clearTimer();
    const owner = wrapperRef.current?.ownerDocument;
    if (owner && hoverShown.current) recentHoverExit.set(owner, performance.now());
    hoverShown.current = false;
    touchRef.current = false;
    setVisible(false);
  }, [clearTimer]);
  const show = useCallback(
    (immediate: boolean) => {
      clearTimer();
      if (suppressed) return;
      void loadTooltipLayer();
      const owner = wrapperRef.current?.ownerDocument;
      const previousExit = owner ? recentHoverExit.get(owner) : undefined;
      const warm = previousExit !== undefined && performance.now() - previousExit < hoverGraceMs;
      setInstant(immediate || warm);
      const reveal = () => {
        hoverShown.current = !immediate;
        setVisible(true);
      };
      if (immediate || warm) reveal();
      else timerRef.current = setTimeout(reveal, delay);
    },
    [clearTimer, delay, suppressed],
  );

  useEffect(() => {
    if (!suppressed) return;
    hoverShown.current = false;
    keyboardFocusRef.current = false;
    const timeout = window.setTimeout(hide, 0);
    return () => window.clearTimeout(timeout);
  }, [hide, suppressed]);
  useEffect(() => clearTimer, [clearTimer]);

  useEffect(() => {
    if (!renderedVisible) return;
    const dismiss = () => {
      hoverRef.current = false;
      keyboardFocusRef.current = false;
      hide();
    };
    const onDocumentClick = (event: MouseEvent) => {
      if (event.target instanceof Element && event.target.closest("a[href]")) {
        dismiss();
      }
    };
    window.addEventListener("popstate", dismiss);
    window.addEventListener("hashchange", dismiss);
    window.addEventListener("dt:route-change", dismiss);
    window.addEventListener("blur", dismiss);
    document.addEventListener("click", onDocumentClick, true);
    return () => {
      window.removeEventListener("popstate", dismiss);
      window.removeEventListener("hashchange", dismiss);
      window.removeEventListener("dt:route-change", dismiss);
      window.removeEventListener("blur", dismiss);
      document.removeEventListener("click", onDocumentClick, true);
    };
  }, [hide, renderedVisible]);

  useEffect(() => {
    if (!renderedVisible) return;
    const dismissOutside = (event: PointerEvent) => {
      if (
        wrapperRef.current &&
        !wrapperRef.current.contains(event.target as Node)
      ) {
        hoverRef.current = false;
        keyboardFocusRef.current = false;
        hoverShown.current = false;
        hide();
      }
    };
    document.addEventListener("pointerdown", dismissOutside, true);
    return () => document.removeEventListener("pointerdown", dismissOutside, true);
  }, [hide, renderedVisible]);

  if (!isValidElement(children)) return children;
  const describedBy = [children.props["aria-describedby"], id]
    .filter(Boolean)
    .join(" ");
  const tooltipText = description ? `${label}. ${description}` : label;

  return (
    <Wrapper
      ref={setWrapperRef}
      className={Wrapper === "span" ? `inline-flex ${className ?? ""}` : className}
      onPointerEnter={(event) => {
        if (event.pointerType === "touch") return;
        if (Wrapper === "li" && isNestedControl(event.target)) return;
        hoverRef.current = true;
        show(false);
      }}
      onPointerOverCapture={(event) => {
        if (Wrapper !== "li" || !isNestedControl(event.target)) return;
        hoverRef.current = false;
        hide();
      }}
      onPointerLeave={(event) => {
        if (event.pointerType === "touch") return;
        hoverRef.current = false;
        if (!keyboardFocusRef.current) hide();
      }}
      onPointerDown={(event) => {
        pointerFocusRef.current = true;
        if (Wrapper === "li" && isNestedControl(event.target)) {
          hoverRef.current = false;
          keyboardFocusRef.current = false;
          hoverShown.current = false;
          hide();
          return;
        }
        if (event.pointerType !== "touch") {
          hoverRef.current = false;
          keyboardFocusRef.current = false;
          hoverShown.current = false;
          hide();
          return;
        }
        touchRef.current = true;
        if (renderedVisible) hide();
        else {
          show(true);
          timerRef.current = setTimeout(hide, 3000);
        }
      }}
      onClickCapture={() => {
        if (touchRef.current) return;
        hoverRef.current = false;
        keyboardFocusRef.current = false;
        hoverShown.current = false;
        hide();
      }}
      onPointerUp={() => {
        queueMicrotask(() => {
          pointerFocusRef.current = false;
        });
      }}
      onFocusCapture={(event) => {
        if (Wrapper === "li" && isNestedControl(event.target)) {
          hide();
          return;
        }
        if (pointerFocusRef.current || suppressed) return;
        keyboardFocusRef.current = true;
        show(true);
      }}
      onBlurCapture={(event) => {
        if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
        keyboardFocusRef.current = false;
        if (!hoverRef.current) hide();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") hide();
      }}
    >
      {cloneElement(children, { "aria-describedby": describedBy })}
      {!renderedVisible || !layerMounted ? (
        <span id={id} role="tooltip" className="sr-only">
          {tooltipText}
        </span>
      ) : null}
      {renderedVisible && typeof document !== "undefined"
        ? (
            <Suspense fallback={null}>
              <TooltipLayer
                anchorRef={wrapperRef}
                anchorTarget={anchorTarget}
                id={id}
                label={label}
                instant={instant}
                description={description}
                shortcut={shortcut}
                side={side}
                onMount={markLayerMounted}
              />
            </Suspense>
          )
        : null}
    </Wrapper>
  );
}

export { placeTooltip, type TooltipSide } from "./tooltip-position";

export default Tooltip;
