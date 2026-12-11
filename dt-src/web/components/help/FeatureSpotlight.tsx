"use client";

import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { computePosition, flip, offset, shift, type Placement } from "@floating-ui/dom";
import { Sparkles, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  dismissSpotlight,
  getDismissedSpotlightsSnapshot,
  getServerSpotlightsSnapshot,
  subscribeFeatureSpotlights,
} from "@/lib/feature-spotlights";

export interface FeatureSpotlightProps {
  /** Stable unique spotlight ID persisted once dismissed. */
  id: string;
  /** Target element this non-blocking whisper anchors to. */
  anchorRef: React.RefObject<HTMLElement | null>;
  title: string;
  description: string;
  placement?: Placement;
  enabled?: boolean;
}

/**
 * Non-blocking contextual feature whisper (R71 Batch B · B.2).
 *
 * Zero dimmed backdrop, max 1 whisper per surface, permanently dismissed on
 * acknowledgment, and replayable via Settings / Help.
 */
export function FeatureSpotlight({
  id,
  anchorRef,
  title,
  description,
  placement = "bottom-start",
  enabled = true,
}: FeatureSpotlightProps) {
  const { t } = useTranslation();
  const dismissed = useSyncExternalStore(
    subscribeFeatureSpotlights,
    getDismissedSpotlightsSnapshot,
    getServerSpotlightsSnapshot,
  );
  const floatingRef = useRef<HTMLDivElement | null>(null);
  const [coords, setCoords] = useState<{ x: number; y: number; ready: boolean }>({
    x: 16,
    y: 16,
    ready: false,
  });

  const visible = enabled && !dismissed.has(id);

  useLayoutEffect(() => {
    if (!visible) return;
    const anchor = anchorRef.current;
    const floating = floatingRef.current;
    if (!anchor || !floating) return;

    let cancelled = false;
    const reposition = () => {
      if (!anchor.isConnected || !floating.isConnected) return;
      const style = window.getComputedStyle(anchor);
      const rect = anchor.getBoundingClientRect();
      if (
        style.display === "none" ||
        style.visibility === "hidden" ||
        anchor.getClientRects().length === 0 ||
        (rect.width === 0 && rect.height === 0)
      ) {
        if (!cancelled) setCoords((prev) => ({ ...prev, ready: false }));
        return;
      }
      void computePosition(anchor, floating, {
        placement,
        middleware: [offset(10), flip({ padding: 12 }), shift({ padding: 12 })],
      })
        .then(({ x, y }) => {
          if (!cancelled) {
            setCoords({ x: Math.round(x), y: Math.round(y), ready: true });
          }
        })
        .catch(() => {
          if (!cancelled) setCoords({ x: 16, y: 56, ready: true });
        });
    };

    reposition();
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      cancelled = true;
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [anchorRef, placement, visible]);

  useEffect(() => {
    if (!visible) return;
    const anchor = anchorRef.current;
    const handleAnchorClick = () => dismissSpotlight(id);
    if (anchor) {
      anchor.addEventListener("click", handleAnchorClick, { once: true });
    }
    const handleOutsidePointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (!target) return;
      if (floatingRef.current?.contains(target) || anchor?.contains(target)) return;
      dismissSpotlight(id);
    };
    document.addEventListener("pointerdown", handleOutsidePointerDown, true);
    return () => {
      if (anchor) anchor.removeEventListener("click", handleAnchorClick);
      document.removeEventListener("pointerdown", handleOutsidePointerDown, true);
    };
  }, [anchorRef, id, visible]);

  if (!visible || typeof document === "undefined") return null;

  return createPortal(
    <div
      ref={floatingRef}
      role="status"
      aria-live="polite"
      data-testid={`feature-spotlight-${id}`}
      style={{
        position: "fixed",
        left: `${coords.x}px`,
        top: `${coords.y}px`,
        opacity: coords.ready ? 1 : 0,
      }}
      className="pointer-events-auto z-[70] w-72 max-w-[calc(100vw-24px)] rounded-2xl border border-[color-mix(in_srgb,var(--primary)_35%,var(--border))] bg-[var(--card)] p-3 text-[var(--foreground)] shadow-xl transition-opacity duration-150"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5 text-[11.5px] font-semibold text-[var(--primary)]">
          <Sparkles size={13} aria-hidden="true" />
          <span>{title}</span>
        </div>
        <button
          type="button"
          aria-label={t("Close")}
          onClick={() => dismissSpotlight(id)}
          className="inline-flex h-5 w-5 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <X size={12} />
        </button>
      </div>
      <p className="mt-1.5 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
        {description}
      </p>
      <div className="mt-2.5 flex justify-end">
        <button
          type="button"
          data-testid={`spotlight-dismiss-${id}`}
          onClick={() => dismissSpotlight(id)}
          className="rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[11px] font-semibold text-[var(--primary-foreground)] transition hover:opacity-90"
        >
          {t("spotlight_got_it", { defaultValue: "知道了" })}
        </button>
      </div>
    </div>,
    document.body,
  );
}
