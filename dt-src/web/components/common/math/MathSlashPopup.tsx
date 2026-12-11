"use client";

import type { RefObject } from "react";
import { useTranslation } from "react-i18next";
import type { MathSymbolItem } from "@/lib/math-input";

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
  if (matches.length === 0) return null;

  return (
    <div
      ref={popupRef}
      data-math-slash-popup="true"
      className={`absolute left-0 z-[75] ${
        placement === "below" ? "top-full mt-1.5" : "bottom-full mb-2"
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
        <div className="max-h-[240px] overflow-y-auto">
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
                onMouseEnter={() => onHoverIndex(index)}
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
