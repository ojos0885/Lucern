"use client";

import { useEffect, useState } from "react";
import { ArrowUpRight, ChevronDown, Maximize2, Minimize2, Pin, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { READER_CLEAR_FLASH_EVENT } from "@/lib/reading-reader-action";

export const READER_PIN_SNIP_EVENT = "lucern:reader-pin-snip";

export interface PinnedSnipItem {
  id: string;
  locator: number;
  label: string;
  imageDataUrl: string;
  bbox?: [number, number, number, number];
}

export interface StickyPinTrayProps {
  onJumpToLocator?: (locator: number, bbox?: [number, number, number, number]) => void;
}

/**
 * 0-Token Sticky Figure / Equation Split-Pin Floating Tray (R82-B2 · Extension E3).
 *
 * Docked inside the reader viewport at bottom-left (`absolute bottom-3 left-3`)
 * so it never collides with the ReadingCompanion chat composer on the right,
 * and supports 1-click collapse to a compact pill.
 */
export function StickyPinTray({ onJumpToLocator }: StickyPinTrayProps) {
  const { t } = useTranslation();
  const [pins, setPins] = useState<PinnedSnipItem[]>([]);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    const onPin = (event: Event) => {
      const detail = (event as CustomEvent<Omit<PinnedSnipItem, "id">>).detail;
      if (!detail || !detail.imageDataUrl) return;
      const item: PinnedSnipItem = {
        id: `pin_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        locator: detail.locator,
        label: detail.label || `p.${detail.locator}`,
        imageDataUrl: detail.imageDataUrl,
        bbox: detail.bbox,
      };
      setPins((prev) => [item, ...prev].slice(0, 2));
      setCollapsed(false);
    };
    window.addEventListener(READER_PIN_SNIP_EVENT, onPin);
    return () => window.removeEventListener(READER_PIN_SNIP_EVENT, onPin);
  }, []);

  if (pins.length === 0) return null;

  return (
    <div
      data-testid="sticky-pin-tray"
      aria-label={t("r82.paper.stickyPinTitle")}
      className="pointer-events-none absolute bottom-3 left-3 z-30 flex max-w-[min(420px,calc(100%-1.5rem))] flex-col items-start gap-2"
    >
      {collapsed ? (
        <button
          type="button"
          data-testid="sticky-pin-collapse-btn"
          aria-expanded="false"
          onClick={() => setCollapsed(false)}
          className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-card/95 px-3 py-1.5 text-[11.5px] font-medium text-[var(--foreground)] shadow-lg backdrop-blur-md transition hover:bg-[var(--muted)]"
        >
          <Pin size={12} className="text-[var(--primary)]" />
          <span>{t("wp07.stickyPin.expandTray", { count: pins.length })}</span>
        </button>
      ) : (
        <>
          <button
            type="button"
            data-testid="sticky-pin-collapse-btn"
            aria-expanded="true"
            onClick={() => setCollapsed(true)}
            className="pointer-events-auto inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-card/92 px-2.5 py-0.5 text-[10.5px] font-medium text-[var(--muted-foreground)] shadow-sm backdrop-blur-md transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <ChevronDown size={11} />
            <span>{t("wp07.stickyPin.collapse")}</span>
          </button>
          {pins.map((pin) => {
            const expanded = expandedId === pin.id;
            return (
              <div
                key={pin.id}
                data-testid={`sticky-pin-card-${pin.locator}`}
                className={`pointer-events-auto overflow-hidden rounded-2xl border border-[var(--border)] bg-card/95 shadow-xl backdrop-blur-md transition-[color,background-color,border-color,transform,opacity] duration-150 ease-out ${
                  expanded ? "w-[min(420px,calc(100%-1.5rem))]" : "w-[270px]"
                }`}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] px-3 py-1.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => onJumpToLocator?.(pin.locator, pin.bbox)}
                    className="inline-flex min-w-0 items-center gap-1 font-semibold text-[var(--primary)] hover:underline"
                    aria-label={`${pin.label} — ${t("r82.paper.stickyPinJump")}`}
                  >
                    <Pin size={11} className="shrink-0" />
                    <span className="truncate">{pin.label}</span>
                    <ArrowUpRight size={11} className="shrink-0" />
                  </button>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      aria-label={expanded ? t("r82.paper.stickyPinShrink") : t("r82.paper.stickyPinExpand")}
                      onClick={() => setExpandedId(expanded ? null : pin.id)}
                      className="inline-flex h-5 w-5 items-center justify-center rounded text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                    >
                      {expanded ? <Minimize2 size={11} /> : <Maximize2 size={11} />}
                    </button>
                    <button
                      type="button"
                      aria-label={t("Close")}
                      onClick={() => {
                        setPins((prev) => prev.filter((item) => item.id !== pin.id));
                        window.dispatchEvent(
                          new CustomEvent(READER_CLEAR_FLASH_EVENT, {
                            detail: { locator: pin.locator },
                          }),
                        );
                      }}
                      className="inline-flex h-5 w-5 items-center justify-center rounded text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                    >
                      <X size={11} />
                    </button>
                  </div>
                </div>
                <div className={`overflow-auto bg-[var(--background)] p-1.5 ${expanded ? "max-h-[55vh]" : "max-h-[175px]"}`}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={pin.imageDataUrl} alt={pin.label} className="block w-full h-auto rounded-lg" />
                </div>
              </div>
            );
          })}
        </>
      )}
    </div>
  );
}
