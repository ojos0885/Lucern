"use client";

import { ChevronLeft, ChevronRight, Maximize, X, ZoomIn, ZoomOut } from "lucide-react";

import type { LightboxImage } from "@/lib/reading-images";
import { SourceImage } from "@/shared/ui/SourceImage";

export type { LightboxImage };
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import { PreferenceButton } from "./ReaderDisplayControls";

const MIN_IMAGE_ZOOM = 1;
const MAX_IMAGE_ZOOM = 6;
const DOUBLE_TAP_ZOOM = 2.5;
const WHEEL_STEP = 0.002;
const BUTTON_STEP = 1.25;

interface ImageView {
  scale: number;
  x: number;
  y: number;
}

const FIT_VIEW: ImageView = { scale: 1, x: 0, y: 0 };

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

/** The controls a Tab press may land on, in DOM order. */
function focusableControls(root: HTMLElement): HTMLElement[] {
  return Array.from(
    root.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
  ).filter((node) => node.tabIndex >= 0);
}

interface LightboxProps {
  images: readonly LightboxImage[];
  index: number;
  onIndexChange: (index: number) => void;
  onClose: () => void;
}

/** Full-screen viewer for a picture from the text or EPUB reader. */
export function ReaderImageLightbox(props: LightboxProps) {
  const current = props.images[props.index] ?? props.images[0];
  if (!current?.src.trim()) return null;
  return <PictureDialog {...props} current={current} />;
}

function PictureDialog({
  images,
  index,
  onIndexChange,
  onClose,
  current,
}: LightboxProps & { current: LightboxImage }) {
  const hasNeighbours = images.length > 1;
  const atFirst = index <= 0;
  const atLast = index >= images.length - 1;
  const { t } = useTranslation();
  const backdropRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    captured: boolean;
  } | null>(null);
  const dragMovedRef = useRef(false);
  const pressOnStageRef = useRef<boolean | null>(null);
  const [view, setView] = useState<ImageView>(FIT_VIEW);

  useEffect(() => {
    const root = backdropRef.current;
    if (!root) return;
    const active = document.activeElement;
    if (active && active !== root && root.contains(active)) return;
    if (active && active !== document.body) return;
    root.focus({ preventScroll: true });
  }, [index, images.length, view.scale]);

  const zoomByFactor = useCallback((factor: number) => {
    setView((current) => {
      const scale = Math.min(
        MAX_IMAGE_ZOOM,
        Math.max(MIN_IMAGE_ZOOM, current.scale * factor),
      );
      if (scale === current.scale) return current;
      return scale === MIN_IMAGE_ZOOM ? FIT_VIEW : { ...current, scale };
    });
  }, []);

  const resetView = useCallback(() => setView(FIT_VIEW), []);

  const stepTo = useCallback(
    (next: number) => {
      if (next < 0 || next >= images.length || next === index) return;
      setView(FIT_VIEW);
      onIndexChange(next);
    },
    [images.length, index, onIndexChange],
  );

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    backdropRef.current?.focus();
    return () => previous?.focus?.();
  }, []);

  useEffect(() => {
    const node = backdropRef.current;
    if (!node) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const unit =
        event.deltaMode === 1
          ? 16
          : event.deltaMode === 2
            ? node.clientHeight
            : 1;
      const delta = Math.max(-40, Math.min(40, event.deltaY * unit));
      zoomByFactor(Math.exp(-delta * WHEEL_STEP));
    };
    node.addEventListener("wheel", onWheel, { passive: false });
    return () => node.removeEventListener("wheel", onWheel);
  }, [zoomByFactor]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "Tab") {
        const root = backdropRef.current;
        if (!root) return;
        const controls = focusableControls(root);
        if (controls.length === 0) {
          event.preventDefault();
          root.focus();
          return;
        }
        const first = controls[0];
        const last = controls[controls.length - 1];
        const active = document.activeElement as HTMLElement | null;
        if (!active || !root.contains(active)) {
          event.preventDefault();
          (event.shiftKey ? last : first).focus();
          return;
        }
        if (event.shiftKey && (active === first || active === root)) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && active === last) {
          event.preventDefault();
          first.focus();
        }
        return;
      }
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        event.preventDefault();
        event.stopPropagation();
        if (!hasNeighbours) return;
        stepTo(event.key === "ArrowLeft" ? index - 1 : index + 1);
        return;
      }
      if (event.key === "+" || event.key === "=") {
        event.preventDefault();
        zoomByFactor(BUTTON_STEP);
      } else if (event.key === "-") {
        event.preventDefault();
        zoomByFactor(1 / BUTTON_STEP);
      } else if (event.key === "0") {
        event.preventDefault();
        resetView();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose, resetView, zoomByFactor, hasNeighbours, index, stepTo]);

  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      ref={backdropRef}
      role="dialog"
      aria-modal="true"
      aria-label={t("Image")}
      tabIndex={-1}
      data-reader-no-page-turn=""
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      className="fixed inset-0 z-modal flex items-center justify-center bg-black/85"
    >
      <div
        className="absolute inset-0 flex items-center justify-center p-6"
        style={{ overflow: "hidden", touchAction: "none" }}
        onClick={(event) => {
          if (event.target !== event.currentTarget) return;
          if (dragMovedRef.current) return;
          if (pressOnStageRef.current === false) return;
          onClose();
        }}
        onPointerDown={(event) => {
          pressOnStageRef.current = event.target === event.currentTarget;
          dragMovedRef.current = false;
          if (view.scale <= MIN_IMAGE_ZOOM) return;
          dragRef.current = {
            pointerId: event.pointerId,
            startX: event.clientX,
            startY: event.clientY,
            originX: view.x,
            originY: view.y,
            captured: false,
          };
        }}
        onPointerMove={(event) => {
          const drag = dragRef.current;
          if (!drag || drag.pointerId !== event.pointerId) return;
          const x = drag.originX + event.clientX - drag.startX;
          const y = drag.originY + event.clientY - drag.startY;
          if (!dragMovedRef.current) {
            const travelled =
              Math.abs(event.clientX - drag.startX) +
              Math.abs(event.clientY - drag.startY);
            dragMovedRef.current = travelled > 3;
            if (dragMovedRef.current && !drag.captured) {
              drag.captured = true;
              event.currentTarget.setPointerCapture?.(event.pointerId);
            }
          }
          setView((current) => ({ ...current, x, y }));
        }}
        onPointerUp={() => {
          dragRef.current = null;
        }}
        onPointerCancel={() => {
          dragRef.current = null;
        }}
        onDoubleClick={() => {
          setView((current) =>
            current.scale > MIN_IMAGE_ZOOM
              ? FIT_VIEW
              : { scale: DOUBLE_TAP_ZOOM, x: 0, y: 0 },
          );
        }}
      >
        <SourceImage
          key={current.src}
          src={current.src}
          alt={current.alt}
          draggable={false}
          className="h-auto w-auto select-none object-contain shadow-[0_20px_60px_rgba(0,0,0,0.45)]"
          style={{
            maxWidth: "92vw",
            maxHeight: "88vh",
            transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})`,
          }}
        />
      </div>

      <div className="pointer-events-none absolute inset-x-0 bottom-4 flex justify-center">
        <div
          role="toolbar"
          aria-label={t("Zoom level")}
          className="pointer-events-auto flex items-center gap-0.5 rounded-xl bg-black/75 px-1.5 py-1 text-white ring-1 ring-white/15"
        >
          {hasNeighbours && (
            <>
              <PreferenceButton
                label={t("Previous image")}
                icon={ChevronLeft}
                disabled={atFirst}
                onClick={() => stepTo(index - 1)}
              />
              <span className="min-w-[44px] text-center text-[12px] tabular-nums text-white/80">
                {`${index + 1} / ${images.length}`}
              </span>
              <PreferenceButton
                label={t("Next image")}
                icon={ChevronRight}
                disabled={atLast}
                onClick={() => stepTo(index + 1)}
              />
              <span className="mx-1 h-4 w-px bg-white/20" aria-hidden />
            </>
          )}
          <PreferenceButton
            label={t("Zoom out")}
            icon={ZoomOut}
            disabled={view.scale <= MIN_IMAGE_ZOOM}
            onClick={() => zoomByFactor(1 / BUTTON_STEP)}
          />
          <span className="min-w-[52px] text-center text-[12px] tabular-nums">
            {`${Math.round(view.scale * 100)}%`}
          </span>
          <PreferenceButton
            label={t("Zoom in")}
            icon={ZoomIn}
            disabled={view.scale >= MAX_IMAGE_ZOOM}
            onClick={() => zoomByFactor(BUTTON_STEP)}
          />
          <PreferenceButton
            label={t("Fit")}
            icon={Maximize}
            onClick={resetView}
          />
          <PreferenceButton label={t("Close")} icon={X} onClick={onClose} />
        </div>
      </div>
    </div>,
    document.body,
  );
}
