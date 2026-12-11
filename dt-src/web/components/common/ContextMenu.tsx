"use client";

import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import type { LucideIcon } from "lucide-react";

/**
 * The right-click menu shared by messages and citation cards.
 *
 * A browser context menu is where "act on this thing" lives, and the two
 * things here — a message, a citation — both have actions that already
 * existed somewhere else in the UI (copy, retry, delete, open in the reader).
 * This surfaces them under the pointer instead of asking the learner to find
 * the hover row.
 *
 * Deliberate choices:
 *   * Fixed at the pointer, clamped into the viewport, so it never opens off
 *     the edge of a short window.
 *   * Real `role="menu"` / `role="menuitem"`, Escape closes, ↑/↓ move, Enter
 *     runs. A destructive item is last and coloured as such, never first.
 *   * The glass theme only fades the menu in; pointer placement stays exact.
 */

export interface ContextMenuItem {
  label: string;
  icon?: LucideIcon;
  danger?: boolean;
  disabled?: boolean;
  onSelect: () => void;
}

export function ContextMenu({
  x,
  y,
  label,
  items,
  onClose,
}: {
  x: number;
  y: number;
  label: string;
  items: ContextMenuItem[];
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) onClose();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
        return;
      }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      const nodes = Array.from(
        ref.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]:not([disabled])') ?? [],
      );
      if (!nodes.length) return;
      event.preventDefault();
      const current = nodes.indexOf(document.activeElement as HTMLButtonElement);
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = (current + step + nodes.length) % nodes.length;
      nodes[next].focus();
    };
    window.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("keydown", onKeyDown, true);
    const first = ref.current?.querySelector<HTMLButtonElement>('[role="menuitem"]:not([disabled])');
    first?.focus();
    return () => {
      window.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("keydown", onKeyDown, true);
    };
  }, [onClose]);

  // Keep the panel inside the window without measuring twice: the menu is at
  // most ~240×200, so clamping the seeded corner is enough for a fixed size.
  const left = Math.min(Math.max(8, x), Math.max(8, window.innerWidth - 248));
  const top = Math.min(Math.max(8, y), Math.max(8, window.innerHeight - 200));

  return (
    <div
      ref={ref}
      role="menu"
      aria-label={label}
      data-context-menu="true"
      className="fixed z-[220] w-[236px] rounded-xl border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] py-1 shadow-lg"
      style={{ left, top }}
      onContextMenu={(event) => event.preventDefault()}
    >
      <div className="px-3 py-1 text-[10px] font-medium uppercase tracking-wide text-[var(--dt-color-ink-3)]">
        {label}
      </div>
      {items.map((item) => {
        const Icon = item.icon;
        return (
          <button
            key={item.label}
            type="button"
            role="menuitem"
            data-liquid-control="menu-item"
            disabled={item.disabled}
            onClick={() => {
              onClose();
              item.onSelect();
            }}
            className={`flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] outline-none transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-primary)_14%,transparent)] focus-visible:bg-[color-mix(in_srgb,var(--dt-color-primary)_14%,transparent)] disabled:cursor-not-allowed disabled:opacity-40 ${
              item.danger ? "text-[var(--dt-color-danger)]" : "text-[var(--dt-color-ink)]"
            }`}
          >
            {Icon ? <Icon size={14} strokeWidth={1.8} aria-hidden="true" /> : null}
            <span className="min-w-0 flex-1 truncate">{item.label}</span>
          </button>
        );
      })}
      <div className="px-3 pb-0.5 pt-1 text-[10px] text-[var(--dt-color-ink-3)]">
        {t("Esc to close")}
      </div>
    </div>
  );
}

export default ContextMenu;
