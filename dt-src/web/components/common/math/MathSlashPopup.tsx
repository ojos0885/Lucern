"use client";

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import type { MathSymbolItem } from "@/lib/math-input";
import {
  collectProtectedSubmitRects,
  computeSafeFloatingPosition,
  toRectLike,
} from "@/shared/ui/floating-collision";
import type { TooltipSide } from "@/shared/ui/tooltip-position";

export interface MathSlashPopupProps {
  listId: string;
  popupRef?: RefObject<HTMLDivElement | null>;
  query: string;
  matches: readonly MathSymbolItem[];
  activeIndex: number;
  onHoverIndex: (index: number) => void;
  onSelect: (item: MathSymbolItem) => void;
  placement?: "above" | "below";
}

export function MathSlashPopup({
  listId,
  popupRef,
  query,
  matches,
  activeIndex,
  onHoverIndex,
  onSelect,
  placement = "above",
}: MathSlashPopupProps) {
  const { t } = useTranslation();
  const localRef = useRef<HTMLDivElement | null>(null);
  const activeRef = popupRef ?? localRef;
  const hoverIndexRef = useRef<number | null>(null);
  const preferredSide: TooltipSide = placement === "below" ? "bottom" : "top";
  const [layout, setLayout] = useState<{
    side: TooltipSide;
    maxListHeight: number;
    leftOffset: number;
  }>({ side: preferredSide, maxListHeight: 240, leftOffset: 0 });

  useLayoutEffect(() => {
    const el = activeRef.current;
    const parent = el?.parentElement;
    if (!el || !parent || typeof window === "undefined") return;
    const updateSide = () => {
      const anchorRect = toRectLike(parent.getBoundingClientRect());
      const box = el.getBoundingClientRect();
      const panelW = el.offsetWidth || box.width || 310;
      const panelH = el.offsetHeight || box.height || 220;
      const placed = computeSafeFloatingPosition({
        anchor: anchorRect,
        panel: {
          width: panelW,
          height: panelH,
          minHeight: 120,
        },
        preferredSide,
        align: "start",
        viewport: { width: window.innerWidth, height: window.innerHeight },
        gap: 8,
        margin: 8,
        avoidRects: collectProtectedSubmitRects(el),
      });
      const nextSide: TooltipSide =
        placed.side === "bottom" || placed.side === "top"
          ? placed.side
          : preferredSide;
      const nextMaxListHeight = Math.min(240, Math.max(88, placed.maxHeight - 36));
      const nextLeftOffset = Math.round(placed.left - anchorRect.left);
      setLayout((prev) =>
        prev.side === nextSide &&
        prev.maxListHeight === nextMaxListHeight &&
        prev.leftOffset === nextLeftOffset
          ? prev
          : { side: nextSide, maxListHeight: nextMaxListHeight, leftOffset: nextLeftOffset },
      );
    };
    updateSide();
    window.addEventListener("resize", updateSide);
    window.addEventListener("scroll", updateSide, true);
    return () => {
      window.removeEventListener("resize", updateSide);
      window.removeEventListener("scroll", updateSide, true);
    };
  }, [activeRef, matches.length, preferredSide]);

  useEffect(() => {
    if (hoverIndexRef.current === activeIndex) {
      hoverIndexRef.current = null;
      return;
    }
    const el = document.getElementById(`${listId}-option-${activeIndex}`);
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex, listId]);

  if (matches.length === 0) return null;

  return (
    <div
      ref={activeRef}
      data-math-slash-popup="true"
      data-math-floating=""
      data-side={layout.side}
      data-align="start"
      style={layout.leftOffset !== 0 ? { left: `${layout.leftOffset}px` } : undefined}
      className={`absolute left-0 z-popover ${
        layout.side === "bottom" ? "top-full mt-1.5" : "bottom-full mb-2"
      }`}
    >
      <div
        id={listId}
        role="listbox"
        aria-label={t("LaTeX formula commands")}
        className="w-[310px] overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--popover)] py-1 shadow-[var(--dt-shadow-md)]"
      >
        <div className="flex items-center justify-between px-3 pb-1 pt-1 text-[10.5px] font-medium text-[var(--muted-foreground)]">
          <span>
            {t("Formula autocomplete")} <code className="font-mono">{`\\${query}`}</code>
          </span>
          <span className="font-mono text-[10px]">{"Tab / Enter"}</span>
        </div>
        <div
          className="overflow-y-auto"
          style={{ maxHeight: `${layout.maxListHeight}px` }}
        >
          {matches.map((item, index) => {
            const active = index === activeIndex;
            return (
              <button
                key={item.id}
                id={`${listId}-option-${index}`}
                type="button"
                role="option"
                aria-selected={active}
                data-liquid-control="menu-item"
                onMouseDown={(e) => {
                  // Prevent textarea blur before selection completes.
                  e.preventDefault();
                }}
                onMouseEnter={() => {
                  hoverIndexRef.current = index;
                  onHoverIndex(index);
                }}
                onClick={() => onSelect(item)}
                className={`flex w-full items-center gap-2.5 px-3 py-1.5 text-left text-[12.5px] transition-colors ${
                  active
                    ? "bg-primary/10 text-[var(--foreground)]"
                    : "hover:bg-muted/50"
                }`}
              >
                <span className="inline-flex h-6 min-w-[36px] shrink-0 items-center justify-center rounded-md border border-border/80 bg-[var(--card)] px-1.5 font-serif text-[13px] font-medium text-[var(--primary)]">
                  {item.glyph}
                </span>
                <span className="min-w-0 flex-1 truncate text-[var(--foreground)]">
                  {t(item.labelKey)}
                </span>
                <code className="shrink-0 font-mono text-[11px] text-[var(--muted-foreground)]">
                  {item.command}
                </code>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
